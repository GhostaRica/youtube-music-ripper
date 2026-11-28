import curses
from functools import partial
from urllib.parse import urlparse, parse_qs

from Modules import youtube, image_utils
from Modules.config import CONFIG
from classes.music import AlbumType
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

def playlist_menu(stdscr, album: Album):
    curses.curs_set(0)
    current = 0

    while True:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = "Select songs to download (SPACE to toggle, A to toggle all, E to edit, ENTER to confirm):"
        stdscr.addstr(0, 0, header[:width - 1], curses.A_BOLD)

        unavailable_count = sum(1 for song in album.songs if not song.available)
        if unavailable_count:
            note = f"{unavailable_count} song(s) can't be downloaded and are grayed out."
            stdscr.addstr(1, 0, note[:width - 1], UiHelper.gray_attr())

        max_visible = height - 3
        start = max(0, current - max_visible + 1)
        end = min(album.get_songs_count(), start + max_visible)

        for idx in range(start, end):
            song = album.songs[idx]
            y = 2 + idx - start

            if song.available:
                marker = "[X]" if song.selected else "[ ]"
                title_str = f"{marker} {song.title} ({format_duration(song.duration)})"
                attr = curses.A_NORMAL
            else:
                title_str = f"[-] {song.title} — {song.unavailable_reason}"
                attr = UiHelper.gray_attr()

            if idx == current:
                attr |= curses.A_REVERSE

            stdscr.addstr(y, 2, title_str[:width - 4], attr)

        key = stdscr.getch()

        if key == curses.KEY_UP and current > 0:
            current -= 1
        elif key == curses.KEY_DOWN and current < album.get_songs_count() - 1:
            current += 1
        elif key in (curses.KEY_ENTER, 10, 13):
            break
        elif key == ord(' '):
            song = album.songs[current]
            if song.available:
                song.selected = not song.selected
        elif key in (ord('a'), ord('A')):
            # Turn everything off if anything is selected, otherwise turn everything back on.
            available = [song for song in album.songs if song.available]
            new_state = not any(song.selected for song in available)
            for song in available:
                song.selected = new_state
        elif key == ord('e'):
            song_menu(stdscr, album.songs[current])

        stdscr.refresh()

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
