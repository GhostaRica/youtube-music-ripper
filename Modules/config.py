import json
from pathlib import Path
from typing import Any, Optional
from platformdirs import user_config_dir

APP_NAME = "yt_ripa"

CONFIG_DIR = Path(user_config_dir(APP_NAME))
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = CONFIG_DIR / "Settings.json"

if not CONFIG_FILE.exists():
    CONFIG_FILE.write_text("{}", encoding="utf-8")

with CONFIG_FILE.open("r", encoding="utf-8") as f:
    JsonConfig = json.load(f)

# Choice settings: stored value -> label shown in the settings menu.
FILENAME_FORMATS = {
    "title": "Title",
    "track_title": "01 - Title",
    "artist_title": "Artist - Title",
    "track_artist_title": "01 - Artist - Title",
}

EXISTING_FILE_ACTIONS = {
    "skip": "Skip",
    "overwrite": "Overwrite",
    "rename": "Keep both (rename new)",
}

COOKIE_BROWSERS = {
    "none": "Off",
    "firefox": "Firefox",
    "chrome": "Chrome",
    "chromium": "Chromium",
    "brave": "Brave",
    "edge": "Edge",
    "opera": "Opera",
    "vivaldi": "Vivaldi",
    "safari": "Safari",
}


def _save_json() -> None:
    with CONFIG_FILE.open("w", encoding="utf-8") as f:
        json.dump(JsonConfig, f, indent=4)


class _Setting:
    """A config value backed by a key in Settings.json."""

    def __init__(self, key: str, default: Any, choices: Optional[dict] = None):
        self.key = key
        self.default = default
        self.choices = choices

    def __get__(self, obj, owner=None):
        if obj is None:
            return self

        value = JsonConfig.get(self.key, self.default)
        if self.choices is not None and value not in self.choices:
            return self.default  # Hand-edited or outdated value.
        return value

    def __set__(self, obj, value) -> None:
        JsonConfig[self.key] = value
        _save_json()


class Config:
    download_dir = _Setting("DOWNLOAD_DIR", str(Path.home() / "Downloads"))
    group_by_artist = _Setting("GROUP_BY_ARTIST", True)
    group_by_album = _Setting("GROUP_BY_ALBUM", True)
    filename_format = _Setting("FILENAME_FORMAT", "title", choices=FILENAME_FORMATS)
    existing_files = _Setting("EXISTING_FILES", "skip", choices=EXISTING_FILE_ACTIONS)
    save_cover_file = _Setting("SAVE_COVER_FILE", False)
    use_various_artists = _Setting("USE_VARIOUS_ARTISTS", True)
    cookies_browser = _Setting("COOKIES_BROWSER", "none", choices=COOKIE_BROWSERS)

    def reset(self) -> None:
        """Restores every setting to its default."""
        JsonConfig.clear()
        _save_json()


CONFIG = Config()
