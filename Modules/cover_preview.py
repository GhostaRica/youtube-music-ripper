"""
Terminal previews of cover images, downloaded in the background.

Covers are drawn with the upper half block character: the foreground is
one pixel and the background the pixel below it, so every terminal cell
shows two full-colour pixels. See CoverRenderer for the fallbacks.
"""

import io
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import requests
from PIL import Image, ImageEnhance, ImageOps

from Modules.image_utils import crop_to_square

HALF_BLOCK = "▀"

# Dark -> bright. Bright pixels get dense characters, which reads well on dark terminals.
RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"

LOADING = "loading"
FAILED = "failed"


def image_to_ascii(img: Image.Image, width: int, height: int) -> list[str]:
    """
    Renders an image as `height` lines of `width` characters.

    Terminal cells are about twice as tall as they are wide, so a square
    cover should be rendered with width == 2 * height.
    """
    gray = ImageOps.autocontrast(img.convert("L")).resize((width, height))
    pixels = gray.load()
    scale = (len(RAMP) - 1) / 255

    return [
        "".join(RAMP[int(pixels[x, y] * scale)] for x in range(width))
        for y in range(height)
    ]


# --- Colour half blocks -----------------------------------------------------

_CUBE_LEVELS = [0, 95, 135, 175, 215, 255]
_XTERM_RGB = [
    *[(_CUBE_LEVELS[i // 36], _CUBE_LEVELS[(i // 6) % 6], _CUBE_LEVELS[i % 6]) for i in range(216)],
    *[(8 + 10 * i,) * 3 for i in range(24)],
]  # Colours 16-255 (0-15 are user-themed, so they're never used)


def _redmean(a: tuple, b: tuple) -> float:
    """Cheap perceptual colour distance; keeps skin tones from turning grey."""
    rm = (a[0] + b[0]) / 2
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return (2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db


def rgb_to_xterm256(r: int, g: int, b: int) -> int:
    """Nearest colour (16-255) in the standard xterm 256-colour palette."""
    return 16 + min(range(240), key=lambda i: _redmean((r, g, b), _XTERM_RGB[i]))


def xterm256_to_rgb(index: int) -> tuple[int, int, int]:
    return _XTERM_RGB[index - 16]


def quantize_cover(img: Image.Image, width: int, rows: int, colors: int):
    """
    Shrinks the image to width x (rows * 2) pixels with at most `colors` colours.

    Returns (palette, grid): palette is a list of RGB tuples, grid is `rows`
    rows of (top, bottom) palette indexes, one per terminal cell.
    """
    small = img.convert("RGB").resize((width, rows * 2), Image.LANCZOS)
    paletted = small.quantize(colors=max(2, colors), method=Image.Quantize.MEDIANCUT)
    raw = paletted.getpalette()[:3 * max(2, colors)]
    palette = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    pixels = paletted.load()

    grid = [
        [(pixels[x, 2 * row], pixels[x, 2 * row + 1]) for x in range(width)]
        for row in range(rows)
    ]
    return palette, grid


class CoverRenderer:
    """
    Draws covers with curses using the best method the terminal supports:

    - "direct":   24-bit colour terminals (e.g. TERM=xterm-direct): exact colours.
    - "palette":  redefines colours 16+ to the cover's own palette (exact colours).
                  Call restore() when done, or the terminal keeps the changed colours.
    - "xterm256": maps pixels to the nearest of the standard 256 colours.
    - "ascii":    brightness-only ASCII art.
    """

    FIRST_SLOT = 16   # First colour / pair number we use; lower ones belong to the UI.
    MAX_COLORS = 64

    def __init__(self):
        import curses
        self._curses = curses

        self._saved_colors: dict[int, tuple[int, int, int]] = {}

        has_256 = curses.has_colors() and curses.COLORS >= 256
        spare_pairs = max(0, curses.COLOR_PAIRS - self.FIRST_SLOT - 1) if has_256 else 0
        # Each cell needs a (top, bottom) pair, so k colours can need up to k*k pairs.
        self._max_colors = min(self.MAX_COLORS, int(spare_pairs ** 0.5))

        if self._max_colors < 4:
            self.mode = "ascii"
        elif curses.COLORS >= 1 << 24:
            self.mode = "direct"
        elif curses.can_change_color():
            self.mode = "palette"
        else:
            self.mode = "xterm256"

    def draw(self, stdscr, y: int, x: int, img: Image.Image, width: int, rows: int) -> None:
        if self.mode == "ascii":
            for i, line in enumerate(image_to_ascii(img, width, rows)):
                self._addstr(stdscr, y + i, x, line, 0)
            return

        curses = self._curses
        # Only the approximate 256-colour mode benefits from a saturation boost.
        boosted = ImageEnhance.Color(img).enhance(1.35 if self.mode == "xterm256" else 1.0)
        palette, grid = quantize_cover(boosted, width, rows, self._max_colors)

        if self.mode == "direct":
            colour_of = [(r << 16) | (g << 8) | b for r, g, b in palette]
        elif self.mode == "palette":
            for i, (r, g, b) in enumerate(palette):
                slot = self.FIRST_SLOT + i
                if slot not in self._saved_colors:
                    self._saved_colors[slot] = curses.color_content(slot)
                curses.init_color(slot, r * 1000 // 255, g * 1000 // 255, b * 1000 // 255)
            colour_of = [self.FIRST_SLOT + i for i in range(len(palette))]
        else:
            colour_of = [rgb_to_xterm256(*rgb) for rgb in palette]

        pairs: dict[tuple[int, int], int] = {}
        for row_index, row in enumerate(grid):
            for col, (top, bottom) in enumerate(row):
                key = (colour_of[top], colour_of[bottom])
                if key not in pairs:
                    pair = self.FIRST_SLOT + len(pairs)
                    curses.init_pair(pair, *key)
                    pairs[key] = pair
                self._addstr(stdscr, y + row_index, x + col, HALF_BLOCK, curses.color_pair(pairs[key]))

    def restore(self, stdscr) -> None:
        """Puts back any palette colours that were redefined."""
        if not self._saved_colors:
            return

        for slot, rgb in self._saved_colors.items():
            self._curses.init_color(slot, *rgb)
        stdscr.refresh()

        if os.name != "nt":
            # Also ask the terminal to reset those slots to its own theme defaults,
            # which may differ from the standard values curses knows about.
            sys.stdout.write("\x1b]104;" + ";".join(map(str, self._saved_colors)) + "\x07")
            sys.stdout.flush()

        self._saved_colors.clear()

    def _addstr(self, stdscr, y: int, x: int, text: str, attr: int) -> None:
        height, width = stdscr.getmaxyx()
        if 0 <= y < height and x + len(text) < width:
            try:
                stdscr.addstr(y, x, text, attr)
            except self._curses.error:
                pass


def _trim_black_bars(img: Image.Image) -> Image.Image:
    """Removes letterbox bars (e.g. on YouTube's 4:3 hqdefault thumbnails)."""
    mask = img.convert("L").point(lambda p: 255 if p > 20 else 0)
    box = mask.getbbox()
    if box and (box[2] - box[0]) * (box[3] - box[1]) > 0.3 * img.width * img.height:
        return img.crop(box)
    return img


class CoverCache:
    """Downloads covers on worker threads; `get` never blocks."""

    def __init__(self, workers: int = 4):
        self._images: dict[tuple, object] = {}  # candidate urls -> Image | LOADING | FAILED
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=workers)

    def get(self, urls: list[Optional[str]]):
        """
        Returns the first of `urls` that loads as an Image, LOADING while
        still trying, or FAILED if none of them work.
        """
        key = tuple(dict.fromkeys(url for url in urls if url))
        if not key:
            return FAILED

        with self._lock:
            state = self._images.get(key)
            if state is None:
                self._images[key] = LOADING
                self._pool.submit(self._fetch, key)
                return LOADING
            return state

    def _fetch(self, key: tuple) -> None:
        result = FAILED

        for url in key:
            try:
                response = requests.get(url, timeout=10)
                response.raise_for_status()
                with Image.open(io.BytesIO(response.content)) as img:
                    # Big enough for real image protocols (Kitty/Sixel), still cheap to keep around.
                    result = crop_to_square(_trim_black_bars(img.convert("RGB"))).resize((512, 512), Image.LANCZOS)
                break
            except Exception:
                continue  # e.g. maxresdefault.jpg doesn't exist for older videos

        with self._lock:
            self._images[key] = result

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
