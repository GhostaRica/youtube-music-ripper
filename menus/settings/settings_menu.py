from typing import Optional

from menus.menu_item import MenuItem
from menus.utils.helper import UiHelper
from Modules import youtube
from Modules.config import CONFIG, FILENAME_FORMATS, EXISTING_FILE_ACTIONS, COOKIE_BROWSERS

def settings_menu(stdscr):
    helper = UiHelper(stdscr)
    title = "⚙️ Settings"
    subtitle = "Use ↑↓ to navigate, Enter to select/toggle, ESC to go back\n"

    while True:
        # Rebuilt every loop so the displayed values are always current.
        menu_items = [
            MenuItem.header("📁 Folders"),
            MenuItem("download_dir", "Download Directory", CONFIG.download_dir, action=edit_download_dir),
            MenuItem("group_artist", "Group by Artist Folder", CONFIG.group_by_artist, action=toggle_group_artist),
            MenuItem("group_album", "Group by Album Folder", CONFIG.group_by_album, action=toggle_group_album),
            MenuItem("various_artists", "Use \"Various Artists\" for Compilations", CONFIG.use_various_artists, action=toggle_various_artists,
                     description="When no artist is on every song of an album, file it under \"Various Artists\"."),

            MenuItem.header("🎵 Files"),
            MenuItem("filename_format", "Filename Format", FILENAME_FORMATS[CONFIG.filename_format], action=choose_filename_format,
                     description="Track numbers are left out for singles."),
            MenuItem("existing_files", "If File Already Exists", EXISTING_FILE_ACTIONS[CONFIG.existing_files], action=choose_existing_files,
                     description="Skip lets you re-run an album to fetch only the songs that are missing."),
            MenuItem("save_cover", "Save cover.jpg in Album Folder", CONFIG.save_cover_file, action=toggle_save_cover,
                     description="Used by music servers like Jellyfin, Plex and Navidrome. Only for album folders."),

            MenuItem.header("🛠️ Advanced"),
            MenuItem("cookies", "Cookies from Browser", COOKIE_BROWSERS[CONFIG.cookies_browser], action=choose_cookies_browser,
                     description="Uses your browser's YouTube login to unblock age-restricted and members-only\n"
                                 "songs and the bot check. NOTE: requires Deno to be installed: https://deno.com"),

            MenuItem.header(""),
            MenuItem("reset", "Reset to Defaults", action=reset_settings),
            MenuItem("back", "Return to Main Menu"),
        ]

        selected = helper.render_option_menu(title, subtitle, menu_items)

        if selected is None or selected.id == "back":
            break

        if selected.action:
            selected.action(stdscr)

def choose_option(stdscr, title: str, options: dict, current: str) -> Optional[str]:
    """Shows a list of options and returns the chosen key, or None if ESC was pressed."""
    helper = UiHelper(stdscr)
    keys = list(options)
    helper.selected_idx = keys.index(current) if current in keys else 0

    items = [
        MenuItem(key, f"{label}{'  (current)' if key == current else ''}")
        for key, label in options.items()
    ]

    selected = helper.render_option_menu(title, "Enter to select, ESC to cancel\n", items)
    return selected.id if selected else None

def edit_download_dir(stdscr):
    helper = UiHelper(stdscr)
    result = helper.render_input_menu(
        "📁 Edit Download Directory",
        "Enter new path",
        CONFIG.download_dir
    )

    if result not in ("__ESC__", ""):
        CONFIG.download_dir = result

def choose_cookies_browser(stdscr):
    title = "🍪 Cookies from Browser"
    choice = choose_option(stdscr, title, COOKIE_BROWSERS, CONFIG.cookies_browser)
    if choice is None:
        return

    if choice == "none":
        CONFIG.cookies_browser = choice
        return

    helper = UiHelper(stdscr)
    stdscr.clear()
    helper.render_title(title)
    stdscr.addstr(2, 0, f"Checking {COOKIE_BROWSERS[choice]} cookies...")
    stdscr.refresh()

    error, warning = youtube.check_cookie_setup(choice)

    if error:
        helper.render_message(title, [error, "", "The setting was not changed."])
        return

    CONFIG.cookies_browser = choice
    lines = [f"Now using cookies from {COOKIE_BROWSERS[choice]}."]
    if warning:
        lines += ["", warning]
    helper.render_message(title, lines)

def reset_settings(stdscr):
    key = UiHelper(stdscr).render_message(
        "⚙️ Reset to Defaults",
        ["This resets every setting, including the download directory."],
        footer="Press Y to reset, any other key to cancel.",
    )

    if key in (ord("y"), ord("Y")):
        CONFIG.reset()

def toggle_group_artist(stdscr):
    CONFIG.group_by_artist = not CONFIG.group_by_artist

def toggle_group_album(stdscr):
    CONFIG.group_by_album = not CONFIG.group_by_album

def toggle_save_cover(stdscr):
    CONFIG.save_cover_file = not CONFIG.save_cover_file

def toggle_various_artists(stdscr):
    CONFIG.use_various_artists = not CONFIG.use_various_artists

def choose_filename_format(stdscr):
    choice = choose_option(stdscr, "🏷️ Filename Format", FILENAME_FORMATS, CONFIG.filename_format)
    if choice:
        CONFIG.filename_format = choice

def choose_existing_files(stdscr):
    choice = choose_option(stdscr, "📄 If File Already Exists", EXISTING_FILE_ACTIONS, CONFIG.existing_files)
    if choice:
        CONFIG.existing_files = choice
