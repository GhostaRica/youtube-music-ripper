import curses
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
from menus.utils.text import char_width, clip_text, text_width, wrap_text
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
        stdscr.addstr(3, 0, clip_text(f"Checking ({index}/{total}): {song_title}", width - 1))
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
                song = album.songs[0]
                if not song.available:
                    helper.render_message(title, [f"'{song.title}' can't be downloaded: {song.unavailable_reason}"])
                    return

            if playlist_menu(stdscr, album):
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
            if playlist_menu(stdscr, album):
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
        stdscr.addstr(y, x, clip_text(text, limit), attr)
    except curses.error:
        pass

def _cover_state(covers: CoverCache, song: Song, album: Album):
    """The song's own cover, then YouTube's always-present thumbnail, then the album cover."""
    fallback = f"https://i.ytimg.com/vi/{song.video_id}/hqdefault.jpg" if song.video_id else None
    return covers.get([song.thumbnail_url, fallback, album.cover_url])

# (key, label) of the fields that can be edited in the preview panel.
EDIT_FIELDS = [
    ("title", "Title"),
    ("artist", "Artist"),
    ("album", "Album"),
    ("album_artist", "Album artist"),
    ("track", "Track"),
    ("year", "Year"),
    ("start", "Start"),
    ("end", "End"),
]

LABEL_WIDTH = 14  # Fits "Album artist: "

def _label(text: str) -> str:
    return f"{text + ':':<{LABEL_WIDTH}}"

def get_album_artist(song: Song, album: Album) -> str:
    """The album artist that will be written to the song's tags and used for its folder."""
    if song.album_artist is not None:
        return song.album_artist
    if album.custom_artist:
        return album.custom_artist
    if CONFIG.use_various_artists and album.type != AlbumType.SINGLE and album.is_compilation:
        return "Various Artists"
    return album.artist

def parse_time(text: str) -> int:
    """'90', '1:30' or '1:01:30' -> seconds."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(part.strip().isdigit() for part in parts):
        raise ValueError("Use seconds or m:ss, e.g. 95 or 1:35")
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds

def _field_value(song: Song, album: Album, key: str) -> str:
    if key == "title":
        return song.title
    if key == "artist":
        return ", ".join(song.artists)
    if key == "album":
        return album.name
    if key == "album_artist":
        return get_album_artist(song, album)
    if key == "track":
        return str(song.track_number)
    if key == "year":
        return str(song.year) if song.year else ""
    if key == "start":
        return format_duration(song.start_time) if song.start_time is not None else "0:00"
    if key == "end":
        return format_duration(song.end_time if song.end_time is not None else song.duration)
    return ""

def _apply_field(song: Song, album: Album, key: str, text: str) -> Optional[str]:
    """Validates and stores an edited value. Returns an error message, or None on success."""
    text = text.strip()

    if key == "title":
        if not text:
            return "Title can't be empty"
        song.title = text
    elif key == "artist":
        artists = [a.strip() for a in text.split(",") if a.strip()]
        if not artists:
            return "Enter at least one artist (comma separated)"
        song.artists = artists
    elif key == "album":
        if not text:
            return "Album can't be empty"
        album.name = text
    elif key == "album_artist":
        if not text:
            return "Album artist can't be empty"
        if song.album_artist is not None:
            song.album_artist = text
        elif text != get_album_artist(song, album):  # Unchanged: keep choosing it automatically.
            album.custom_artist = text
    elif key == "track":
        if not text.isdigit() or int(text) < 1:
            return "Track must be a number of 1 or more"
        song.track_number = int(text)
    elif key == "year":
        if text and not (text.isdigit() and len(text) == 4):
            return "Year must be 4 digits (or empty)"
        song.year = int(text) if text else None
    elif key in ("start", "end"):
        try:
            seconds = parse_time(text) if text else None
        except ValueError as e:
            return str(e)

        start = seconds if key == "start" else song.start_time
        end = seconds if key == "end" else song.end_time
        if song.duration is not None and seconds is not None and seconds > song.duration:
            return f"The song is only {format_duration(song.duration)} long"
        if (start or 0) >= (end if end is not None else song.duration or float("inf")):
            return "End must be after start"

        # Store "no trim" as None so untouched songs aren't cut at all.
        if key == "start":
            song.start_time = seconds or None
        else:
            song.end_time = None if seconds is None or seconds == song.duration else seconds

    return None

def _toggle_album_artist_link(song: Song, album: Album) -> str:
    """Links or unlinks the song's album artist. Returns a message for the user."""
    if song.album_artist is None:
        song.album_artist = get_album_artist(song, album)
        return "Unlinked: changes only apply to this song"
    song.album_artist = None
    return "Linked: uses the same album artist as the other songs"

def _album_artist_text(song: Song, album: Album, width: int) -> str:
    """The album artist, marked when it's unlinked, clipped to `width` columns."""
    name = get_album_artist(song, album) or "-"
    if song.album_artist is None:
        return clip_text(name, width)
    marker = " (unlinked)"
    return clip_text(name, width - len(marker)) + marker

def _edit_inline(stdscr, y: int, x: int, width: int, label: str, value: str) -> Optional[str]:
    """One-line text editor drawn in place. Returns the text, or None on ESC."""
    buffer = list(value)
    cursor = len(buffer)
    field_x = x + len(label)
    field_width = max(1, width - len(label) - 1)
    curses.curs_set(1)

    try:
        while True:
            # Scroll horizontally so the cursor stays visible.
            offset = 0
            cursor_x = text_width("".join(buffer[:cursor]))
            while cursor_x >= field_width and offset < cursor:
                cursor_x -= char_width(buffer[offset])
                offset += 1
            visible = clip_text("".join(buffer[offset:]), field_width)
            padding = " " * (field_width - text_width(visible))
            _put(stdscr, y, x, label, curses.A_BOLD)
            _put(stdscr, y, field_x, visible + padding, curses.A_UNDERLINE)
            stdscr.move(y, field_x + cursor_x)
            stdscr.refresh()

            key = stdscr.get_wch()
            if key == -1 or key == curses.KEY_RESIZE:
                continue
            if key in ("\x1b",):
                return None
            if key in ("\n", "\r", curses.KEY_ENTER):
                return "".join(buffer)
            if key in (curses.KEY_BACKSPACE, "\x7f", "\x08"):
                if cursor > 0:
                    cursor -= 1
                    del buffer[cursor]
            elif key == curses.KEY_DC:
                if cursor < len(buffer):
                    del buffer[cursor]
            elif key == curses.KEY_LEFT:
                cursor = max(0, cursor - 1)
            elif key == curses.KEY_RIGHT:
                cursor = min(len(buffer), cursor + 1)
            elif key == curses.KEY_HOME:
                cursor = 0
            elif key == curses.KEY_END:
                cursor = len(buffer)
            elif isinstance(key, str) and key.isprintable():
                buffer.insert(cursor, key)
                cursor += 1
    except curses.error:
        return None
    finally:
        curses.curs_set(0)

def _draw_preview(stdscr, x: int, panel_width: int, song: Song, album: Album, cover_state,
                  renderer: CoverRenderer, graphics: GraphicsRenderer,
                  edit_field: Optional[int], message: Optional[tuple[str, bool]]):
    """
    Draws the preview panel; in edit mode (edit_field is not None) the fields are editable.

    Returns (graphics_rect, field_rows): the (y, x, cols, rows) rectangle where the
    cover should be shown with terminal graphics (None if it was drawn here), and
    the screen row of each edit field.
    """
    height, _ = stdscr.getmaxyx()
    art_height = max(4, min(16, height - 16, panel_width // 2))
    art_width = art_height * 2
    y = 2
    graphics_rect = None
    field_rows = {}

    if isinstance(cover_state, Image.Image):
        if graphics.available:
            graphics_rect = (y, x, art_width, art_height)  # Left blank; drawn after refresh.
        else:
            renderer.draw(stdscr, y, x, cover_state, art_width, art_height)
        y += art_height
    else:
        message_text = "Loading cover..." if cover_state == LOADING else "No cover available"
        _put(stdscr, y + art_height // 2, x + max(0, (art_width - len(message_text)) // 2), message_text, curses.A_DIM)
        y += art_height

    y += 1
    length = format_duration(song.length)
    if song.is_trimmed:
        length += f" (cut from {format_duration(song.duration)})"

    if edit_field is not None:
        for index, (key, label) in enumerate(EDIT_FIELDS):
            attr = curses.A_REVERSE if index == edit_field else 0
            if key == "album_artist":
                value = _album_artist_text(song, album, panel_width - LABEL_WIDTH)
            else:
                value = _field_value(song, album, key)
            _put(stdscr, y, x, _label(label) + value, attr, panel_width)
            field_rows[index] = y
            y += 1
        _put(stdscr, y, x, _label("Length") + length, curses.A_DIM, panel_width)
        y += 2
        hint = "ENTER change  ↑↓ field  ← back"
        if EDIT_FIELDS[edit_field][0] == "album_artist" and album.get_songs_count() > 1:
            if song.album_artist is None:
                hint = "ENTER change for all  L unlink  ← back"
            else:
                hint = "ENTER change  L link  ← back"
        _put(stdscr, y, x, hint, curses.A_DIM, panel_width)
    else:
        for line in wrap_text(song.title or "Unknown title", panel_width)[:2]:
            _put(stdscr, y, x, line, curses.A_BOLD, panel_width)
            y += 1

        details = [
            ("Artist", ", ".join(song.artists) or (album.artist if song.available else "") or "Unknown"),
            ("Album", album.name or "-"),
            ("Album artist", _album_artist_text(song, album, panel_width - LABEL_WIDTH)),
            ("Track", f"{song.track_number} of {album.get_songs_count()}"),
            ("Length", length),
            ("Year", str(song.year) if song.year else "-"),
        ]
        for label, value in details:
            _put(stdscr, y, x, _label(label) + value, 0, panel_width)
            y += 1

        y += 1
        if not song.available:
            for line in wrap_text(f"✗ Can't download: {song.unavailable_reason}", panel_width)[:2]:
                _put(stdscr, y, x, line, UiHelper.gray_attr(), panel_width)
                y += 1
        elif song.selected:
            _put(stdscr, y, x, "✓ Will be downloaded   → edit", curses.color_pair(1), panel_width)
        else:
            _put(stdscr, y, x, "Not selected   → edit", curses.A_DIM, panel_width)

    if message:
        text, is_error = message
        y += 1
        for line in wrap_text(("✗ " if is_error else "✓ ") + text, panel_width)[:2]:
            _put(stdscr, y, x, line, UiHelper.gray_attr() if is_error else curses.color_pair(1), panel_width)
            y += 1

    return graphics_rect, field_rows

def playlist_menu(stdscr, album: Album) -> bool:
    """Lets the user pick and edit songs. A single song opens straight in the editor.

    Returns True to start downloading, or False if the user cancelled.
    """
    curses.curs_set(0)
    current = 0
    covers = CoverCache()
    renderer = CoverRenderer()
    graphics = GraphicsRenderer()

    # Index into EDIT_FIELDS while editing, else None
    edit_field: Optional[int] = 0 if album.get_songs_count() == 1 else None
    message: Optional[tuple[str, bool]] = None  # (text, is_error) shown in the panel

    # Poll so a cover that finishes downloading shows up without a key press.
    stdscr.timeout(150)
    redraw = True
    drawn_cover = None
    field_rows = {}

    try:
        while True:
            song = album.songs[current]
            cover = _cover_state(covers, song, album)

            if redraw:
                stdscr.erase()  # erase (not clear) avoids flicker on the frequent redraws
                height, width = stdscr.getmaxyx()
                show_preview = width >= PREVIEW_MIN_WIDTH
                panel_width = min(40, width // 2 - 2) if show_preview else 0
                # list | gap, separator, gap | panel, plus the last column curses can't write to
                list_width = width - panel_width - 4 if show_preview else width
                if not show_preview:
                    edit_field = None  # Terminal got too narrow for the panel.

                if edit_field is not None:
                    back_hint = "← when done" if album.get_songs_count() == 1 else "← back to the list"
                    header = f"Editing song details (↑↓ choose field, ENTER to change, {back_hint}):"
                else:
                    edit_hint = ", → edit" if show_preview else ""
                    header = f"Select songs (SPACE toggle, A toggle all{edit_hint}, ENTER download, ESC cancel):"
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
                        cut = "✂ " if row_song.is_trimmed else ""
                        title_str = f"{marker} {row_song.title} ({cut}{format_duration(row_song.length)})"
                        attr = curses.A_NORMAL
                    else:
                        title_str = f"[-] {row_song.title} — {row_song.unavailable_reason}"
                        attr = UiHelper.gray_attr()

                    if idx == current:
                        # While editing, the list keeps a softer highlight so focus is clearly in the panel.
                        attr |= curses.A_BOLD if edit_field is not None else curses.A_REVERSE

                    _put(stdscr, y, 2, title_str, attr, list_width - 4)

                graphics_rect = None
                if show_preview:
                    separator_x = list_width + 1
                    for y in range(2, height - 1):
                        _put(stdscr, y, separator_x, "│", curses.A_DIM)
                    graphics_rect, field_rows = _draw_preview(
                        stdscr, separator_x + 2, panel_width, song, album, cover,
                        renderer, graphics, edit_field, message)

                if graphics_rect is None:
                    graphics.hide()  # Before refresh, so curses can draw text where the image was.
                else:
                    # Rewrite every line. Otherwise curses may scroll lines that moved, and
                    # terminals such as Konsole scroll the image along with them.
                    stdscr.redrawwin()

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
            message = None

            if key == curses.KEY_RESIZE:
                graphics.hide()
                graphics.invalidate()

            elif edit_field is not None:
                # --- Editing the hovered song in the preview panel ---
                if key in (curses.KEY_LEFT, 27):
                    edit_field = None
                elif key == curses.KEY_UP:
                    edit_field = max(0, edit_field - 1)
                elif key == curses.KEY_DOWN:
                    edit_field = min(len(EDIT_FIELDS) - 1, edit_field + 1)
                elif (key in (ord('l'), ord('L')) and album.get_songs_count() > 1
                      and EDIT_FIELDS[edit_field][0] == "album_artist"):
                    message = (_toggle_album_artist_link(song, album), False)
                elif key in (curses.KEY_ENTER, 10, 13) and edit_field in field_rows:
                    field_key, label = EDIT_FIELDS[edit_field]
                    stdscr.timeout(-1)
                    text = _edit_inline(stdscr, field_rows[edit_field], separator_x + 2, panel_width,
                                        _label(label), _field_value(song, album, field_key))
                    stdscr.timeout(150)

                    if text is not None:
                        error = _apply_field(song, album, field_key, text)
                        if error:
                            message = (error, True)
                        elif field_key == "album":
                            message = ("Album name changed for all songs", False)
                        elif field_key == "album_artist" and song.album_artist is None:
                            message = ("Album artist changed for all linked songs", False)

            else:
                # --- Selecting songs in the list ---
                if key == curses.KEY_UP and current > 0:
                    current -= 1
                elif key == curses.KEY_DOWN and current < album.get_songs_count() - 1:
                    current += 1
                elif key == curses.KEY_RIGHT and show_preview:
                    if song.available:
                        edit_field = 0
                    else:
                        message = ("This song can't be downloaded, so it can't be edited", True)
                elif key in (curses.KEY_ENTER, 10, 13):
                    return True
                elif key == 27:  # ESC
                    return False
                elif key == ord(' '):
                    if song.available:
                        song.selected = not song.selected
                elif key in (ord('a'), ord('A')):
                    # Turn everything off if anything is selected, otherwise turn everything back on.
                    available = [s for s in album.songs if s.available]
                    new_state = not any(s.selected for s in available)
                    for s in available:
                        s.selected = new_state
    finally:
        stdscr.timeout(-1)
        renderer.restore(stdscr)
        graphics.close()
        covers.close()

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

    jobs = [
        (song.title, partial(youtube.download_song, song, album.name, get_album_artist(song, album), album.type, downloaded_cover))
        for song in songs
    ]
    run_downloads(stdscr, jobs)
