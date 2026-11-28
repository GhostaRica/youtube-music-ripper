import curses
import textwrap
from functools import partial
from typing import Optional
from urllib.parse import urlparse, parse_qs

from PIL import Image

from Modules import youtube, image_utils
from Modules.cover_preview import CoverCache, CoverRenderer, LOADING
from Modules.terminal_graphics import GraphicsRenderer
from Modules.config import CONFIG
from classes.music import AlbumType, Song
from menus.utils.helper import UiHelper
from classes.music.album import Album
from classes.exceptions import (
    PlaylistNotFoundError,
    PrivatePlaylistError,
    UnknownPlaylistError,
    VideoUnavailableError,
)
from menus.download.download_runner import run_downloads

#TODO this needs a refactor to use the general ui helper instead of doing all this custom stuff

def format_duration(seconds):
    if seconds is None:
        return "?:??"
    minutes = int(seconds) // 60
    seconds = int(seconds) % 60
    return f"{minutes}:{seconds:02d}"

def download_album_menu(stdscr):
    helper = UiHelper(stdscr)
    title = "📥 Download Menu"
    subtitle = "Provide a youtube URL and press Enter"

    while True:
        result = helper.render_input_menu(title, subtitle)

        if result == "__ESC__":
            break

        if result != "":
            pre_download_menu(stdscr, result)

def pre_download_menu(stdscr, url:str):
    helper = UiHelper(stdscr)
    title = "📥 Download Menu"

    def show_progress(index: int, total: int, song_title: str) -> None:
        stdscr.clear()
        width = stdscr.getmaxyx()[1]
        helper.render_title(title)
        stdscr.addstr(2, 0, "Please wait whilst song metadata is being loaded:")
        stdscr.addstr(3, 0, f"Checking ({index}/{total}): {song_title}"[:width - 1])
        stdscr.refresh()

    stdscr.clear()
    helper.render_title(title)
    stdscr.addstr(2, 0, "Please wait whilst song metadata is being loaded:")
    stdscr.refresh()

    parsed_url = urlparse(url)
    query = parse_qs(parsed_url.query)

    try:
        if "youtube.com/playlist" in url:
            playlist_id = query.get("list", [None])[0]
            if not playlist_id:
                helper.render_message(title, ["That playlist URL has no 'list=' id."])
                return

            album = youtube.get_youtube_playlist(playlist_id, progress=show_progress)

            if album.get_songs_count() == 1:
                # TODO when there is only one song i should show the single song menu
                song = album.songs[0]
                if not song.available:
                    helper.render_message(title, [f"'{song.title}' can't be downloaded: {song.unavailable_reason}"])
                    return
            else:
                playlist_menu(stdscr, album)

            start_download(stdscr, album)

        elif "youtu" in url:
            # Case 1: Standard watch URL: https://www.youtube.com/watch?v=VIDEO_ID
            video_id = query.get("v", [None])[0]

            # Case 2: Share URL: https://youtu.be/VIDEO_ID?si=...
            if not video_id and parsed_url.netloc == "youtu.be":
                video_id = parsed_url.path.lstrip("/")

            if not video_id:
                helper.render_message(title, ["Couldn't find a video id in that URL."])
                return

            album = youtube.get_youtube_video(video_id)
            start_download(stdscr, album)

    except (PlaylistNotFoundError, PrivatePlaylistError, UnknownPlaylistError) as e:
        helper.render_message(title, [f"Couldn't load playlist: {e}"])
    except VideoUnavailableError as e:
        helper.render_message(title, [f"This video can't be downloaded: {e.reason}"])

PREVIEW_MIN_WIDTH = 84  # Below this the preview panel is hidden.

def _put(stdscr, y: int, x: int, text: str, attr: int = 0, max_width: Optional[int] = None) -> None:
    """addstr that clips to the screen (and max_width) instead of raising."""
    height, width = stdscr.getmaxyx()
    if not 0 <= y < height or x >= width:
        return
    limit = width - x - 1 if max_width is None else min(max_width, width - x - 1)
    try:
        stdscr.addstr(y, x, text[:max(0, limit)], attr)
    except curses.error:
        pass

def _cover_state(covers: CoverCache, song: Song, album: Album):
    """The song's own cover, then YouTube's always-present thumbnail, then the album cover."""
    fallback = f"https://i.ytimg.com/vi/{song.video_id}/hqdefault.jpg" if song.video_id else None
    return covers.get([song.thumbnail_url, fallback, album.cover_url])

def _draw_preview(stdscr, x: int, panel_width: int, song: Song, album: Album, cover_state,
                  renderer: CoverRenderer, graphics: GraphicsRenderer) -> Optional[tuple[int, int, int, int]]:
    """
    Draws the preview panel. Returns the (y, x, cols, rows) rectangle where the
    cover should be shown with terminal graphics, or None if it was drawn here.
    """
    height, _ = stdscr.getmaxyx()
    art_height = max(4, min(16, height - 14, panel_width // 2))
    art_width = art_height * 2
    y = 2
    graphics_rect = None

    if isinstance(cover_state, Image.Image):
        if graphics.available:
            graphics_rect = (y, x, art_width, art_height)  # Left blank; drawn after refresh.
        else:
            renderer.draw(stdscr, y, x, cover_state, art_width, art_height)
        y += art_height
    else:
        message = "Loading cover..." if cover_state == LOADING else "No cover available"
        _put(stdscr, y + art_height // 2, x + max(0, (art_width - len(message)) // 2), message, curses.A_DIM)
        y += art_height

    y += 1
    for line in textwrap.wrap(song.title or "Unknown title", panel_width)[:2]:
        _put(stdscr, y, x, line, curses.A_BOLD, panel_width)
        y += 1

    details = [
        ("Artist", ", ".join(song.artists) or (album.artist if song.available else "") or "Unknown"),
        ("Album", album.name or "-"),
        ("Track", f"{song.track_number} of {album.get_songs_count()}"),
        ("Length", format_duration(song.duration)),
        ("Year", str(song.year) if song.year else "-"),
    ]
    for label, value in details:
        _put(stdscr, y, x, f"{label + ':':<8}{value}", 0, panel_width)
        y += 1

    y += 1
    if not song.available:
        for line in textwrap.wrap(f"✗ Can't download: {song.unavailable_reason}", panel_width)[:2]:
            _put(stdscr, y, x, line, UiHelper.gray_attr(), panel_width)
            y += 1
    elif song.selected:
        _put(stdscr, y, x, "✓ Will be downloaded", curses.color_pair(1), panel_width)
    else:
        _put(stdscr, y, x, "Not selected", curses.A_DIM, panel_width)

    return graphics_rect

def playlist_menu(stdscr, album: Album):
    curses.curs_set(0)
    current = 0
    covers = CoverCache()
    renderer = CoverRenderer()
    graphics = GraphicsRenderer()

    # Poll so a cover that finishes downloading shows up without a key press.
    stdscr.timeout(150)
    redraw = True
    drawn_cover = None

    try:
        while True:
            song = album.songs[current]
            cover = _cover_state(covers, song, album)

            if redraw:
                stdscr.erase()  # erase (not clear) avoids flicker on the frequent redraws
                height, width = stdscr.getmaxyx()
                show_preview = width >= PREVIEW_MIN_WIDTH
                panel_width = min(40, width // 2 - 2) if show_preview else 0
                list_width = width - panel_width - 3 if show_preview else width

                header = "Select songs to download (SPACE to toggle, A to toggle all, E to edit, ENTER to confirm):"
                _put(stdscr, 0, 0, header, curses.A_BOLD)

                unavailable_count = sum(1 for s in album.songs if not s.available)
                if unavailable_count:
                    note = f"{unavailable_count} song(s) can't be downloaded and are grayed out."
                    _put(stdscr, 1, 0, note, UiHelper.gray_attr())

                max_visible = height - 3
                start = max(0, current - max_visible + 1)
                end = min(album.get_songs_count(), start + max_visible)

                for idx in range(start, end):
                    row_song = album.songs[idx]
                    y = 2 + idx - start

                    if row_song.available:
                        marker = "[X]" if row_song.selected else "[ ]"
                        title_str = f"{marker} {row_song.title} ({format_duration(row_song.duration)})"
                        attr = curses.A_NORMAL
                    else:
                        title_str = f"[-] {row_song.title} — {row_song.unavailable_reason}"
                        attr = UiHelper.gray_attr()

                    if idx == current:
                        attr |= curses.A_REVERSE

                    _put(stdscr, y, 2, title_str, attr, list_width - 4)

                graphics_rect = None
                if show_preview:
                    separator_x = list_width + 1
                    for y in range(2, height - 1):
                        _put(stdscr, y, separator_x, "│", curses.A_DIM)
                    graphics_rect = _draw_preview(stdscr, separator_x + 2, panel_width, song, album, cover, renderer, graphics)

                if graphics_rect is None:
                    graphics.hide()  # Before refresh, so curses can draw text where the image was.

                stdscr.refresh()

                if graphics_rect is not None:
                    # Terminal graphics go straight to the terminal, so only after curses has flushed.
                    graphics.show(id(cover), cover, *graphics_rect)
                drawn_cover = cover
                redraw = False

            key = stdscr.getch()

            if key == -1:  # Timeout: only redraw if the hovered cover changed state.
                redraw = _cover_state(covers, song, album) is not drawn_cover
                continue

            redraw = True

            if key == curses.KEY_RESIZE:
                graphics.hide()
                graphics.invalidate()
            elif key == curses.KEY_UP and current > 0:
                current -= 1
            elif key == curses.KEY_DOWN and current < album.get_songs_count() - 1:
                current += 1
            elif key in (curses.KEY_ENTER, 10, 13):
                break
            elif key == ord(' '):
                if song.available:
                    song.selected = not song.selected
            elif key in (ord('a'), ord('A')):
                # Turn everything off if anything is selected, otherwise turn everything back on.
                available = [s for s in album.songs if s.available]
                new_state = not any(s.selected for s in available)
                for s in available:
                    s.selected = new_state
            elif key == ord('e'):
                graphics.hide()  # Otherwise the image would sit on top of the edit screen.
                stdscr.timeout(-1)
                song_menu(stdscr, song)
                stdscr.timeout(150)
    finally:
        stdscr.timeout(-1)
        renderer.restore(stdscr)
        graphics.close()
        covers.close()

    return [song for song in album.songs if song.selected]

def song_menu(stdscr, song):
    helper = UiHelper(stdscr)
    curses.curs_set(1)
    current = 0
    fields = ["start", "end"]
    field_prompts = {
        "start": "Start time (seconds)",
        "end": "End time (seconds)",
    }

    while True:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        helper.render_title(f"{song['title']}")
        stdscr.addstr(2, 0, f"Duration: {format_duration(int(song['duration']))}")

        for idx, field in enumerate(fields):
            label = field_prompts[field]
            value = song.get(field, "")
            line = f"{label}: {value}"
            attr = curses.A_REVERSE if idx == current else curses.A_NORMAL
            stdscr.addstr(3 + idx, 2, line[:width - 4], attr)

        stdscr.addstr(1, 0, "Use ↑↓ to select a field, ENTER to edit, Q to return", curses.A_DIM)
        stdscr.refresh()

        key = stdscr.getch()

        if key in (curses.KEY_UP, ord('k')) and current > 0:
            current -= 1
        elif key in (curses.KEY_DOWN, ord('j')) and current < len(fields) - 1:
            current += 1
        elif key in (10, 13):
            field = fields[current]
            curses.echo()
            stdscr.addstr(5 + len(fields), 2, f"New value for {field_prompts[field]}: ")
            stdscr.clrtoeol()
            stdscr.refresh()
            try:
                value = stdscr.getstr().decode().strip()
                if value:
                    song[field] = int(value)
            except ValueError:
                pass
            curses.noecho()
        elif key in (ord('q'), ord('Q')):
            break

def start_download(stdscr, album: Album):
    helper = UiHelper(stdscr)
    songs = album.get_selected_songs()

    if not songs:
        helper.render_message("📥 Download Menu", ["No songs selected."])
        return

    try:
        downloaded_cover = image_utils.download_thumbnail(album.cover_url) if album.cover_url else None
    except Exception:
        downloaded_cover = None  # Download the songs without cover art rather than not at all.

    album_artist = album.artist
    if CONFIG.use_various_artists and album.type != AlbumType.SINGLE and album.is_compilation:
        album_artist = "Various Artists"

    jobs = [
        (song.title, partial(youtube.download_song, song, album.name, album_artist, album.type, downloaded_cover))
        for song in songs
    ]
    run_downloads(stdscr, jobs)
