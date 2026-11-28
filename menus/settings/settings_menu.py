from typing import Optional

from menus.menu_item import MenuItem
from menus.utils.helper import UiHelper
from Modules.config import CONFIG, FILENAME_FORMATS, EXISTING_FILE_ACTIONS

def settings_menu(stdscr):
    helper = UiHelper(stdscr)
    title = "⚙️ Settings"
    subtitle = "Use ↑↓ to navigate, Enter to select/toggle, ESC to go back\n"

    while True:
        # Rebuilt every loop so the displayed values are always current.
        menu_items = [
            MenuItem("download_dir", "Download Directory", CONFIG.download_dir, action=edit_download_dir),
            MenuItem("group_artist", "Group by Artist Folder", CONFIG.group_by_artist, action=toggle_group_artist),
            MenuItem("group_album", "Group by Album Folder", CONFIG.group_by_album, action=toggle_group_album),
            MenuItem("filename_format", "Filename Format", FILENAME_FORMATS[CONFIG.filename_format], action=choose_filename_format),
            MenuItem("existing_files", "If File Already Exists", EXISTING_FILE_ACTIONS[CONFIG.existing_files], action=choose_existing_files),
            MenuItem("save_cover", "Save cover.jpg in Album Folder", CONFIG.save_cover_file, action=toggle_save_cover),
            MenuItem("various_artists", "Use \"Various Artists\" for Compilations", CONFIG.use_various_artists, action=toggle_various_artists),
            MenuItem("reset", "Reset to Defaults", action=reset_settings),
            MenuItem("back", "Return to Main Menu")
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
