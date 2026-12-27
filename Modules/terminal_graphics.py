"""
Full-resolution images in the terminal via the Kitty graphics protocol or Sixel.

Images are written straight to the terminal, outside curses, so callers must:
  - call show() only after stdscr.refresh(), so curses' output is flushed first;
  - call invalidate() after anything that repaints the whole screen;
  - call hide() / close() when the image should go away.

detect() must run before curses starts (it talks to the terminal in raw mode).
"""

import base64
import io
import os
import re
import select
import sys
from dataclasses import dataclass
from itertools import groupby
from typing import Optional

from PIL import Image

KITTY = "kitty"
SIXEL = "sixel"


@dataclass
class GraphicsSupport:
    protocol: Optional[str] = None  # KITTY, SIXEL or None
    cell_width: int = 10            # pixels, used to size Sixel images
    cell_height: int = 20


SUPPORT = GraphicsSupport()


# --- Detection ---------------------------------------------------------------

def detect(timeout: float = 0.4) -> GraphicsSupport:
    """Asks the terminal what it supports. Stores and returns the result in SUPPORT."""
    global SUPPORT
    SUPPORT = GraphicsSupport()

    if os.name == "nt" or not (sys.stdin.isatty() and sys.stdout.isatty()):
        return SUPPORT
    if os.environ.get("TMUX") or os.environ.get("TERM", "").startswith(("screen", "tmux")):
        return SUPPORT  # Multiplexers need passthrough wrappers; not worth the fragility.

    import termios
    import tty

    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    response = b""

    try:
        tty.setraw(fd)
        # Kitty graphics query, cell size in pixels, then primary device attributes (DA1).
        # Every terminal answers DA1, so its reply marks the end of the answers.
        os.write(sys.stdout.fileno(),
                 b"\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\"
                 b"\x1b[16t"
                 b"\x1b[c")

        while not re.search(rb"\x1b\[\?[\d;]*c", response):
            ready, _, _ = select.select([fd], [], [], timeout)
            if not ready:
                break
            response += os.read(fd, 1024)
    except OSError:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)

    SUPPORT = parse_responses(response)
    if SUPPORT.protocol == SIXEL and not re.search(rb"\x1b\[6;\d+;\d+t", response):
        _cell_size_from_ioctl(SUPPORT)
    return SUPPORT


def parse_responses(response: bytes) -> GraphicsSupport:
    support = GraphicsSupport()

    cell = re.search(rb"\x1b\[6;(\d+);(\d+)t", response)
    if cell and int(cell[1]) > 0 and int(cell[2]) > 0:
        support.cell_height, support.cell_width = int(cell[1]), int(cell[2])

    da1 = re.search(rb"\x1b\[\?([\d;]*)c", response)
    if b"\x1b_Gi=31;OK" in response:
        support.protocol = KITTY
    elif da1 and b"4" in da1[1].split(b";"):
        support.protocol = SIXEL

    return support


def _cell_size_from_ioctl(support: GraphicsSupport) -> None:
    try:
        import fcntl
        import struct
        import termios
        rows, cols, xpixel, ypixel = struct.unpack(
            "HHHH", fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
        if xpixel and ypixel and rows and cols:
            support.cell_width, support.cell_height = xpixel // cols, ypixel // rows
    except OSError:
        pass


# --- Encoding ----------------------------------------------------------------

def encode_sixel(img: Image.Image, colors: int = 128) -> str:
    """Encodes an image as a Sixel sequence (dithered to `colors` colours)."""
    paletted = img.convert("RGB").quantize(colors=colors, dither=Image.Dither.FLOYDSTEINBERG)
    width, height = paletted.size
    pixels = paletted.tobytes()
    palette = paletted.getpalette()

    # '"1;1;w;h' sets the aspect ratio and size; colours use RGB percentages.
    out = [f'\x1bP0;1;0q"1;1;{width};{height}']
    used = sorted(set(pixels))
    for c in used:
        r, g, b = palette[c * 3:c * 3 + 3]
        out.append(f"#{c};2;{r * 100 // 255};{g * 100 // 255};{b * 100 // 255}")

    for band_top in range(0, height, 6):
        # One bitmask per colour and column: bit n set = pixel in row band_top + n.
        masks: dict[int, bytearray] = {}
        for bit in range(min(6, height - band_top)):
            row = pixels[(band_top + bit) * width:(band_top + bit + 1) * width]
            for x, c in enumerate(row):
                mask = masks.get(c)
                if mask is None:
                    mask = masks[c] = bytearray(width)
                mask[x] |= 1 << bit

        lines = []
        for c, mask in masks.items():
            line = [f"#{c}"]
            for value, run in groupby(mask):
                count = len(list(run))
                char = chr(63 + value)
                line.append(f"!{count}{char}" if count > 3 else char * count)
            lines.append("".join(line))
        out.append("$".join(lines) + "-")  # $ = back to start of band, - = next band

    out.append("\x1b\\")
    return "".join(out)


def _kitty_chunks(control: str, payload: bytes) -> str:
    """Kitty requires base64 payloads in chunks of at most 4096 bytes."""
    data = base64.standard_b64encode(payload)
    chunks = [data[i:i + 4096] for i in range(0, len(data), 4096)] or [b""]
    out = []
    for index, chunk in enumerate(chunks):
        more = 1 if index < len(chunks) - 1 else 0
        keys = f"{control},m={more}" if index == 0 else f"m={more}"
        out.append(f"\x1b_G{keys};{chunk.decode('ascii')}\x1b\\")
    return "".join(out)


# --- Rendering ---------------------------------------------------------------

class GraphicsRenderer:
    """Shows one image at a time in a cell rectangle."""

    KITTY_PLACEMENT = 1

    def __init__(self, support: GraphicsSupport = None):
        self.support = support or SUPPORT
        self._shown: Optional[tuple] = None          # (key, y, x, cols, rows) on screen now
        self._kitty_ids: dict[object, int] = {}      # image key -> uploaded kitty image id
        self._sixel_cache: dict[tuple, str] = {}

    @property
    def available(self) -> bool:
        return self.support.protocol is not None

    def show(self, key, img: Image.Image, y: int, x: int, cols: int, rows: int) -> None:
        """
        Draws `img` (cached under `key`) in the rectangle.

        Call this after every screen refresh: text drawn since the last call may
        have moved or erased the image.
        """
        placement = (key, y, x, cols, rows)
        # An unchanged Sixel is simply drawn over; blanking it first would only flicker.
        if placement != self._shown or self.support.protocol == KITTY:
            self.hide()
        if self.support.protocol == KITTY:
            self._show_kitty(key, img, y, x, cols, rows)
        elif self.support.protocol == SIXEL:
            self._show_sixel(key, img, y, x, cols, rows)
        self._shown = placement

    def hide(self) -> None:
        if self._shown is None:
            return
        _, y, x, cols, rows = self._shown
        if self.support.protocol == KITTY:
            # Remove the placement but keep the uploaded image for later.
            self._write(f"\x1b_Ga=d,d=p,i={self._kitty_ids[self._shown[0]]},p={self.KITTY_PLACEMENT},q=2\x1b\\")
        else:
            # Sixel pixels stay until text is drawn over them, so blank the cells.
            blank = " " * cols
            self._write("\x1b7" + "".join(f"\x1b[{y + 1 + r};{x + 1}H{blank}" for r in range(rows)) + "\x1b8")
        self._shown = None

    def invalidate(self) -> None:
        """The screen was fully repainted; the image needs drawing again."""
        self._shown = None

    def close(self) -> None:
        self.hide()
        if self.support.protocol == KITTY and self._kitty_ids:
            # Free the uploaded image data too.
            self._write("".join(f"\x1b_Ga=d,d=I,i={i},q=2\x1b\\" for i in self._kitty_ids.values()))
            self._kitty_ids.clear()

    def _show_kitty(self, key, img, y, x, cols, rows) -> None:
        if key not in self._kitty_ids:
            image_id = 4200 + len(self._kitty_ids)
            buffer = io.BytesIO()
            img.convert("RGB").save(buffer, format="PNG")
            # a=t: transmit only; q=2: no replies (they would arrive as key presses).
            self._write(_kitty_chunks(f"a=t,f=100,i={image_id},q=2", buffer.getvalue()))
            self._kitty_ids[key] = image_id

        # c/r: scale into this many cells; C=1: don't move the cursor.
        self._write(f"\x1b7\x1b[{y + 1};{x + 1}H"
                    f"\x1b_Ga=p,i={self._kitty_ids[key]},p={self.KITTY_PLACEMENT},c={cols},r={rows},C=1,q=2\x1b\\"
                    f"\x1b8")

    def _show_sixel(self, key, img, y, x, cols, rows) -> None:
        width, height = cols * self.support.cell_width, rows * self.support.cell_height
        size = min(width, height)  # covers are square
        size -= size % 6  # Sixel draws 6-pixel bands; a partial band could spill into the next row
        cache_key = (key, size)

        if cache_key not in self._sixel_cache:
            self._sixel_cache[cache_key] = encode_sixel(img.resize((size, size), Image.LANCZOS))

        self._write(f"\x1b7\x1b[{y + 1};{x + 1}H{self._sixel_cache[cache_key]}\x1b8")

    @staticmethod
    def _write(data: str) -> None:
        sys.stdout.write(data)
        sys.stdout.flush()
