import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from typing import Callable, Optional

from yt_dlp import YoutubeDL, DownloadError
from yt_dlp.cookies import extract_cookies_from_browser
from yt_dlp.utils import download_range_func
from mutagen.id3 import ID3, APIC
from mutagen.easyid3 import EasyID3

from Modules.config import CONFIG
from classes.exceptions import (
    PlaylistNotFoundError,
    PrivatePlaylistError,
    UnknownPlaylistError,
    VideoUnavailableError,
    SongDownloadError,
)
from classes.music import Album, AlbumType, Song

# ----------------------
# Ensure yt-dlp can find ffmpeg/ffprobe
# ----------------------
try:
    # If running as a PyInstaller one-file exe
    base_path = sys._MEIPASS
except AttributeError:
    # Running normally (not bundled)
    base_path = os.path.abspath(".")

# ffmpeg binaries are in the same folder we bundled them into
ffmpeg_folder = Path(base_path)

# Prepend to PATH so yt-dlp can find ffmpeg/ffprobe
os.environ["PATH"] = str(ffmpeg_folder) + os.pathsep + os.environ.get("PATH", "")

AUDIO_FORMAT = "bestaudio/best"

# Called with (status text, fraction from 0 to 1, or None when that's unknown).
DownloadProgress = Callable[[str, Optional[float]], None]


class _SilentLogger:
    """Swallows yt-dlp output so it doesn't draw over the curses UI. Errors are raised instead."""
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass
    def progress_bar(self): return None  # Used while reading browser cookies.


def _base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _SilentLogger(),
    }

    if CONFIG.cookies_browser != "none":
        # Signed-in requests need YouTube's JS challenge solved, which needs Deno + yt-dlp-ejs.
        opts["cookiesfrombrowser"] = (CONFIG.cookies_browser,)

    return opts


def check_cookie_setup(browser: str) -> tuple[Optional[str], Optional[str]]:
    """
    Checks that cookies from `browser` can be used.

    Returns (error, warning). An error means the setting won't work at all;
    a warning means it works but probably won't help.
    """
    if shutil.which("deno") is None:
        return ("Deno is not installed (or not on your PATH). It's required for "
                "downloading with browser cookies. Install it from https://deno.com "
                "and try again.", None)

    try:
        jar = extract_cookies_from_browser(browser, logger=_SilentLogger())
    except Exception as e:
        return (f"Couldn't read cookies from {browser}: {e}", None)

    if not any(cookie.domain.endswith("youtube.com") for cookie in jar):
        return (None, f"No YouTube cookies found in {browser}. Sign in to YouTube "
                      "in that browser first, otherwise this won't make a difference.")

    return (None, None)


# (substring in the yt-dlp error, short reason shown to the user). First match wins.
_ERROR_REASONS = [
    ("private video", "Private video"),
    ("confirm your age", "Age-restricted"),
    ("not a bot", "Blocked by YouTube bot check (try again later)"),
    ("members-only", "Members only"),
    ("channel's members", "Members only"),
    ("in your country", "Blocked in your country"),
    ("copyright", "Blocked for copyright"),
    ("premieres in", "Not released yet"),
    ("cookies database", "Couldn't read browser cookies (see Settings > YouTube Login)"),
    ("requested format is not available", "No downloadable audio"),
    ("403", "Forbidden by YouTube (HTTP 403)"),
    ("429", "Rate limited by YouTube (HTTP 429)"),
    ("removed", "Removed from YouTube"),
    ("terminated", "Channel terminated"),
    ("unavailable", "Video unavailable"),
    ("ffmpeg", "ffmpeg failed to convert the audio"),
]


def describe_error(error: Exception) -> str:
    """Turns a yt-dlp error into a short, human readable reason."""
    msg = str(error)
    lower = msg.lower()

    for needle, reason in _ERROR_REASONS:
        if needle in lower:
            return reason

    if "no video formats found" in lower and CONFIG.cookies_browser != "none":
        # Usually the JS challenge failed for a signed-in request.
        return "No formats found (is Deno installed and up to date?)"

    # Strip "ERROR: [youtube] <id>: " prefix and keep the first line.
    msg = re.sub(r"^ERROR:\s*", "", msg)
    msg = re.sub(r"^\[[^\]]+\]\s*[\w-]+:\s*", "", msg)
    msg = msg.strip().splitlines()[0] if msg.strip() else type(error).__name__
    return msg[:80]


def _watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _fill_song(song: Song, info: dict) -> None:
    # YouTube truncates long video titles ("..."); YouTube Music's track name is the full one.
    song.title = info.get("track") or info.get("title") or song.title
    song.artists = list(dict.fromkeys(info.get("artists") or []))
    song.duration = info.get("duration") or song.duration
    song.year = info.get("release_year")
    song.thumbnail_url = _best_thumbnail(info) or song.thumbnail_url


def _best_thumbnail(info: dict) -> Optional[str]:
    thumbnails = info.get("thumbnails") or []
    return thumbnails[-1].get("url") if thumbnails else info.get("thumbnail")


def _extract_playlist_flat(playlist_id) -> dict:
    """Fetches the playlist's entries without resolving every video (fast, never fails per-video)."""
    opts = _base_opts() | {"extract_flat": "in_playlist"}

    with YoutubeDL(opts) as ydl:
        try:
            info = ydl.extract_info(f"https://www.youtube.com/playlist?list={playlist_id}", download=False)
        except DownloadError as e:
            error_msg = str(e).lower()
            if "404" in error_msg or "does not exist" in error_msg or "unavailable" in error_msg:
                raise PlaylistNotFoundError(playlist_id) from e
            elif "private" in error_msg or "sign in" in error_msg:
                raise PrivatePlaylistError(playlist_id) from e
            else:
                raise UnknownPlaylistError(f"Unknown error occurred: {describe_error(e)}") from e

    if not info or not info.get("entries"):
        raise UnknownPlaylistError("The playlist is empty.")

    info["entries"] = [entry for entry in info["entries"] if entry]
    return info


def get_youtube_playlist(
    playlist_id,
    progress: Optional[Callable[[int, int, str], None]] = None,
) -> Album:
    """
    Get an Album from youtube with a playlist_id.

    Every song is checked individually, so songs that can't be downloaded
    (private, region-blocked, age-restricted, ...) are marked unavailable
    instead of failing the whole playlist.

    Args:
        progress: optional callback(index, total, title) while songs are being checked.
    """
    info = _extract_playlist_flat(playlist_id)
    entries = info["entries"]

    album = Album()
    album.name = re.sub(r'(?i)^album\s*-\s*', '', info.get("title") or "").strip()
    album.type = AlbumType.ALBUM if len(entries) > 1 else AlbumType.SINGLE

    first_available: Optional[dict] = None
    opts = _base_opts() | {"format": AUDIO_FORMAT}

    with YoutubeDL(opts) as ydl:
        for index, entry in enumerate(entries, start=1):
            video_id = entry.get("id")
            song = Song(
                video_id=video_id,
                title=entry.get("title") or video_id,
                duration=entry.get("duration"),
                track_number=index,
                # Even unavailable songs usually still have a thumbnail.
                thumbnail_url=_best_thumbnail(entry),
            )

            if progress:
                progress(index, len(entries), song.title)

            try:
                video_info = ydl.extract_info(entry.get("url") or _watch_url(video_id), download=False)
            except DownloadError as e:
                video_info = None
                song.unavailable_reason = describe_error(e)
            else:
                if video_info is None:
                    song.unavailable_reason = "Video unavailable"

            if video_info:
                _fill_song(song, video_info)
                if first_available is None:
                    first_available = video_info
            else:
                song.selected = False

            album.add_song(song)

    source = first_available or info
    thumbnails = source.get("thumbnails") or []
    album.cover_url = thumbnails[-1]["url"] if thumbnails else source.get("thumbnail")

    first_artist_list = list(dict.fromkeys(source.get("artists") or []))
    if first_artist_list:
        album.artist = first_artist_list[0]
    else:
        album.artist = source.get("artist") or source.get("uploader") or source.get("channel") or ""

    return album


def get_youtube_video(video_id) -> Album:
    """Get an Album-like object for a single YouTube video"""

    video_url = f"https://music.youtube.com/watch?v={video_id}"
    opts = _base_opts() | {"format": AUDIO_FORMAT}

    with YoutubeDL(opts) as ydl:
        try:
            info = ydl.extract_info(video_url, download=False)
        except DownloadError as e:
            raise VideoUnavailableError(video_id, describe_error(e)) from e

    if not info:
        raise VideoUnavailableError(video_id, "Video unavailable")

    album = Album()
    album.name = re.sub(r'(?i)^album\s*-\s*', '', info.get("title") or "").strip()
    album.cover_url = info.get("thumbnail")
    album.type = AlbumType.SINGLE

    song = Song(video_id=video_id)
    _fill_song(song, info)
    song.artists = song.artists or [info.get("artist") or info.get("uploader") or ""]

    album.add_song(song)
    album.artist = song.artists[0] if len(song.artists) == 1 else "Various Artists"

    return album


def get_youtube_playlist_entries(playlist_id) -> list[tuple[str, str]]:
    """Returns (video_id, title) for every entry in the playlist."""
    info = _extract_playlist_flat(playlist_id)
    return [(entry.get("id"), entry.get("title") or entry.get("id")) for entry in info["entries"]]


def _report_progress_to(progress: DownloadProgress, is_trimmed: bool) -> dict:
    """yt-dlp options that pass download and conversion progress on to `progress`."""
    def on_download(status: dict) -> None:
        if status.get("status") != "downloading":
            return
        done = status.get("downloaded_bytes") or 0
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        if total:
            text = f"Downloading... {done / 1_000_000:.1f} / {total / 1_000_000:.1f} MB"
            progress(text, min(1.0, done / total))
        else:
            progress(f"Downloading... {done / 1_000_000:.1f} MB", None)

    def on_postprocess(status: dict) -> None:
        if status.get("status") == "started" and status.get("postprocessor") == "ExtractAudio":
            progress("Converting to MP3...", 1.0)

    # ffmpeg downloads trimmed songs, and yt-dlp gets no progress from it.
    progress("Downloading the selected part..." if is_trimmed else "Starting download...", None)
    return {"progress_hooks": [on_download], "postprocessor_hooks": [on_postprocess]}


def download_song(
    song: Song,
    album_name: str,
    album_artist: str,
    album_type: AlbumType,
    album_cover_path: Optional[str],
    progress: Optional[DownloadProgress] = None,
) -> str:
    """
    Downloads, tags and moves a song into the download dir.

    Returns "downloaded", or "skipped" if the file already exists and the
    existing files setting is "skip". Raises SongDownloadError on failure.
    """
    final_dir = get_destination_dir(album_name, album_artist, album_type)
    destination = os.path.join(final_dir, f"{build_filename(song, album_artist, album_type)}.mp3")

    if os.path.exists(destination) and CONFIG.existing_files == "skip":
        _save_cover_file(final_dir, album_type, album_cover_path)
        return "skipped"  # Checked before downloading so nothing is wasted.

    with TemporaryDirectory() as temp_dir:
        opts = _base_opts() | {
            "format": AUDIO_FORMAT,
            "outtmpl": os.path.join(temp_dir, "%(id)s.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                # Highest MP3 bitrate; the source is already YouTube's best audio stream.
                "preferredquality": "320",
            }],
            "noplaylist": True,
        }

        if song.is_trimmed:
            # Only download the chosen part. None as the end means "until the end".
            end = song.end_time if song.end_time is not None else float("inf")
            opts["download_ranges"] = download_range_func(None, [(song.start_time or 0, end)])

        if progress:
            opts |= _report_progress_to(progress, song.is_trimmed)

        with YoutubeDL(opts) as ydl:
            try:
                ydl.download([_watch_url(song.video_id)])
            except DownloadError as e:
                raise SongDownloadError(song.title, describe_error(e)) from e

        mp3_path = os.path.join(temp_dir, f"{song.video_id}.mp3")
        if not os.path.isfile(mp3_path):
            raise SongDownloadError(song.title, "ffmpeg did not produce an MP3")

        try:
            audio = EasyID3(mp3_path)
            audio["title"] = song.title
            audio["artist"] = ", ".join(song.artists)
            if song.year:
                audio["date"] = str(song.year)
            audio["tracknumber"] = str(song.track_number)
            audio["album"] = album_name
            audio["albumartist"] = album_artist
            audio.save()

            if album_cover_path:
                audio = ID3(mp3_path)
                with open(album_cover_path, "rb") as img:
                    audio.add(APIC(
                        encoding=3,
                        mime="image/jpeg",
                        type=3,
                        desc="Cover",
                        data=img.read(),
                    ))
                audio.save()
        except Exception as e:
            raise SongDownloadError(song.title, f"Failed to write tags: {e}") from e

        try:
            os.makedirs(final_dir, exist_ok=True)

            if os.path.exists(destination):
                if CONFIG.existing_files == "rename":
                    destination = _unique_path(destination)
                else:
                    os.remove(destination)

            shutil.move(mp3_path, destination)
        except OSError as e:
            raise SongDownloadError(song.title, f"Couldn't save file: {e.strerror or e}") from e

    _save_cover_file(final_dir, album_type, album_cover_path)
    return "downloaded"

def _save_cover_file(album_dir: str, album_type: AlbumType, cover_path: Optional[str]) -> None:
    """Saves cover.jpg next to the songs (used by Jellyfin, Plex, Navidrome, ...)."""
    if not (CONFIG.save_cover_file and cover_path):
        return

    # Only inside a dedicated album folder; otherwise albums would share one cover.jpg.
    if not CONFIG.group_by_album or album_type == AlbumType.SINGLE:
        return

    target = os.path.join(album_dir, "cover.jpg")
    if os.path.exists(target):
        return

    try:
        shutil.copyfile(cover_path, target)
    except OSError:
        pass  # A missing cover.jpg isn't worth failing the song over.

def get_destination_dir(album_name: str, album_artist: str, album_type: AlbumType) -> str:
    final_dir = CONFIG.download_dir

    if CONFIG.group_by_artist:
        final_dir = os.path.join(final_dir, sanitize_filename(album_artist))

    if CONFIG.group_by_album and album_type != AlbumType.SINGLE:
        final_dir = os.path.join(final_dir, sanitize_filename(album_name))

    return final_dir

def _unique_path(path: str) -> str:
    """'Song.mp3' -> 'Song (1).mp3', 'Song (2).mp3', ... whichever is free."""
    base, ext = os.path.splitext(path)
    counter = 1
    while os.path.exists(f"{base} ({counter}){ext}"):
        counter += 1
    return f"{base} ({counter}){ext}"

def build_filename(song: Song, album_artist: str, album_type: AlbumType) -> str:
    """Filename (without extension) according to the filename format setting."""
    fmt = CONFIG.filename_format
    parts = []

    # Track numbers only make sense inside an album.
    if fmt.startswith("track_") and album_type != AlbumType.SINGLE:
        parts.append(f"{song.track_number:02d}")

    if "artist" in fmt:
        parts.append(", ".join(song.artists) or album_artist)

    parts.append(song.title)
    return sanitize_filename(" - ".join(part for part in parts if part))

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name)
