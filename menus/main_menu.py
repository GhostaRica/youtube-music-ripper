import curses
import webbrowser

from version import check_for_update, RELEASES_URL
from Modules import updater
from menus.menu_item import MenuItem
from menus.utils.helper import UiHelper
from menus.settings.settings_menu import settings_menu
from menus.download.download_album_menu import download_album_menu
from menus.download.donwload_playlist_menu import download_playlist_menu

def main_menu(stdscr):
    helper = UiHelper(stdscr)
    title = "🎼 Youtube Music Downloader"
    subtitle = "Use ↑↓ to navigate, Enter to select\n"
    
    menu_items = [
        MenuItem("download_album", "Download Album", action=download_album_action),
        MenuItem("download_playlist", "Download Playlist (Experimental)", action=download_playlist_action),
        MenuItem("settings", "Settings", action=settings_action),
        MenuItem("exit", "Exit", action=exit_action),
    ]

    latest_version = check_for_update()
    if latest_version is not None:
        title += f" (v{latest_version} Available)"
        update_item = MenuItem("update", "Update", action=update)
        menu_items.insert(3, update_item)

    while True:
        selected = helper.render_option_menu(title, subtitle, menu_items)

        if selected is not None and selected.action:
            result = selected.action(stdscr)

            if result == "exit":
                break

def download_album_action(stdscr):
    download_album_menu(stdscr)

def download_playlist_action(stdscr):
    download_playlist_menu(stdscr)

def settings_action(stdscr):
    settings_menu(stdscr)

def update(stdscr):
    helper = UiHelper(stdscr)
    latest_version = check_for_update()
    title = f"⬆️  Update to v{latest_version}"

    if not updater.can_self_update():
        # Running from source (or unsupported OS): point the user at the release page.
        webbrowser.open(f"{RELEASES_URL}/tag/v{latest_version}")
        return

    def show(message: str) -> None:
        stdscr.clear()
        helper.render_title(title)
        stdscr.addstr(2, 0, message)
        stdscr.refresh()

    def progress(done: int, total: int) -> None:
        if total:
            pct = done * 100 // total
            bar = "#" * (pct // 4)
            show(f"Downloading... [{bar:<25}] {pct}%  ({done / 1e6:.1f}/{total / 1e6:.1f} MB)")
        else:
            show(f"Downloading... {done / 1e6:.1f} MB")

    show("Starting download...")

    try:
        updater.download_and_install(progress)
    except updater.UpdateError as e:
        show(f"Update failed: {e}\n\nPress any key to go back.")
        stdscr.getch()
        return

    show(f"Updated to v{latest_version}!\n\nPress any key to exit, then start the app again.")
    curses.flushinp()
    stdscr.getch()
    return "exit"

def exit_action(stdscr):
    return "exit"