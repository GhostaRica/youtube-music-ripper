from functools import partial
from urllib.parse import urlparse, parse_qs

from Modules import youtube, image_utils
from menus.utils.helper import UiHelper
from classes.exceptions import PlaylistNotFoundError, PrivatePlaylistError, UnknownPlaylistError
from menus.download.download_runner import run_downloads

#TODO this needs a refactor to use the general ui helper instead of doing all this custom stuff

def format_duration(seconds):
    minutes = int(seconds) // 60
    seconds = int(seconds) % 60
    return f"{minutes}:{seconds:02d}"

def download_playlist_menu(stdscr):
    helper = UiHelper(stdscr)
    title = "📥 Download playlist (experimental)"
    subtitle = "Provide a youtube URL and press Enter"

    while True:
        result = helper.render_input_menu(title, subtitle)

        if result == "__ESC__":
            break

        if result != "":
            pre_download_menu(stdscr, result)

def pre_download_menu(stdscr, url:str):
    helper = UiHelper(stdscr)

    stdscr.clear()
    helper.render_title("📥 Download Menu")
    stdscr.addstr("Please wait whilst song metadata is being loaded:\n")
    stdscr.refresh()

    if "youtube.com/playlist" in url:
        parsed_url = urlparse(url)
        query = parse_qs(parsed_url.query)
        playlist_id = query.get("list", [None])[0]

        try:
            entries = youtube.get_youtube_playlist_entries(playlist_id)
        except (PlaylistNotFoundError, PrivatePlaylistError, UnknownPlaylistError) as e:
            helper.render_message("📥 Download Menu", [f"Couldn't load playlist: {e}"])
            return

        start_download(stdscr, entries)

def _download_video(video_id: str, progress: youtube.DownloadProgress) -> str:
    album = youtube.get_youtube_video(video_id)  # Raises VideoUnavailableError if blocked.
    song = album.songs.pop()

    try:
        downloaded_cover = image_utils.download_thumbnail(album.cover_url) if album.cover_url else None
    except Exception:
        downloaded_cover = None

    return youtube.download_song(song, album.name, album.artist, album.type, downloaded_cover, progress)

def start_download(stdscr, entries: list[tuple[str, str]]):
    jobs = [(title, partial(_download_video, video_id)) for video_id, title in entries]
    run_downloads(stdscr, jobs)
