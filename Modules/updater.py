import os
import sys
import stat
from typing import Optional
from collections.abc import Callable

import requests

from version import get_latest_release

# Asset names produced by .github/workflows/build-*.yml
ASSET_NAMES = {
    "win32": "youtube-music-ripper.exe",
    "linux": "youtube-music-ripper",
}

CHUNK_SIZE = 64 * 1024


class UpdateError(Exception):
    pass


def is_frozen() -> bool:
    """True when running as a PyInstaller-built executable."""
    return getattr(sys, "frozen", False)


def can_self_update() -> bool:
    return is_frozen() and sys.platform in ASSET_NAMES


def _old_path(exe_path: str) -> str:
    return exe_path + ".old"


def cleanup_old_executable() -> None:
    """Remove the leftover executable from a previous Windows update."""
    if not is_frozen():
        return

    old = _old_path(sys.executable)
    if os.path.exists(old):
        try:
            os.remove(old)
        except OSError:
            pass  # Still locked or no permission; try again next launch.


def _find_asset(release: dict) -> dict:
    wanted = ASSET_NAMES.get(sys.platform)
    for asset in release.get("assets", []):
        if asset.get("name") == wanted:
            return asset
    raise UpdateError(f"Release {release.get('tag_name')} has no '{wanted}' download.")


def download_and_install(progress: Optional[Callable[[int, int], None]] = None) -> str:
    """
    Downloads the latest release and replaces the running executable.
    """
    if not can_self_update():
        raise UpdateError("Self-update only works for the released executables.")

    release = get_latest_release()
    if release is None:
        raise UpdateError("Could not fetch release information from GitHub.")

    asset = _find_asset(release)
    total = int(asset.get("size") or 0)

    exe_path = os.path.realpath(sys.executable)
    tmp_path = exe_path + ".new"

    try:
        with requests.get(asset["browser_download_url"], stream=True, timeout=30) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length") or total)
            downloaded = 0

            with open(tmp_path, "wb") as f:
                for chunk in r.iter_content(CHUNK_SIZE):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        progress(downloaded, total)

        if total and downloaded != total:
            raise UpdateError(f"Download incomplete ({downloaded}/{total} bytes).")

        _install(tmp_path, exe_path)

    except PermissionError as e:
        raise UpdateError(
            f"No permission to write to {os.path.dirname(exe_path)}. "
            "Run as a user that can modify the executable."
        ) from e
    except requests.RequestException as e:
        raise UpdateError(f"Download failed: {e}") from e
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    return release.get("tag_name", "")


def _install(new_path: str, exe_path: str) -> None:
    if sys.platform == "win32":
        old = _old_path(exe_path)
        if os.path.exists(old):
            os.remove(old)
        os.rename(exe_path, old)
        try:
            os.rename(new_path, exe_path)
        except OSError:
            os.rename(old, exe_path)  # Roll back so the user isn't left without an exe.
            raise
    else:
        mode = os.stat(exe_path).st_mode
        os.chmod(new_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(new_path, exe_path)
