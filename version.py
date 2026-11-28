import requests
from packaging.version import Version, InvalidVersion

__version__ = "0.6.0"

GITHUB_USER = "GhostaRica"
REPO_NAME = "youtube-music-ripper"
API_URL = f"https://api.github.com/repos/{GITHUB_USER}/{REPO_NAME}/releases/latest"
RELEASES_URL = f"https://github.com/{GITHUB_USER}/{REPO_NAME}/releases"

_latest_release: dict | None = None


def get_latest_release() -> dict | None:
    """Returns the latest GitHub release JSON (cached), or None if unavailable."""
    global _latest_release

    if _latest_release is not None:
        return _latest_release

    try:
        r = requests.get(API_URL, timeout=5)
    except requests.RequestException:
        return None

    if r.status_code != 200:
        return None

    _latest_release = r.json()
    return _latest_release


def check_for_update() -> str | None:
    """Returns the newer version string if one is available, otherwise None."""
    release = get_latest_release()
    if release is None:
        return None

    latest_version = release.get("tag_name", "").lstrip("v")
    if not latest_version:
        return None

    try:
        if Version(latest_version) > Version(__version__):
            return latest_version
    except InvalidVersion:
        return None

    return None
