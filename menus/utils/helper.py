import curses

from menus.menu_item import MenuItem
from menus.utils.text import clip_text

class UiHelper:
    def __init__(self, stdscr) -> None:
        self.stdscr = stdscr
        self.selected_idx = 0

    def render_title(self, title: str) -> None:
        self.stdscr.attron(curses.color_pair(1))
        self.stdscr.addstr(0, 0, title + "\n")
        self.stdscr.attroff(curses.color_pair(1))

    @staticmethod
    def gray_attr() -> int:
        """Attribute for grayed-out / disabled text."""
        if curses.has_colors() and curses.COLORS >= 16:
            return curses.color_pair(2) | curses.A_DIM
        return curses.A_DIM

    def render_message(self, title: str, lines: list[str], footer: str = "Press any key to return.") -> int:
        """Shows a screen of text (clipped to the terminal size) and returns the key pressed."""
        self.stdscr.clear()
        height, width = self.stdscr.getmaxyx()
        self.render_title(title)

        body = list(lines)
        max_lines = max(0, height - 4)
        if len(body) > max_lines:
            hidden = len(body) - max_lines + 1
            body = body[:max_lines - 1] + [f"... and {hidden} more"]

        for y, line in enumerate(body, start=2):
            self.stdscr.addstr(y, 0, clip_text(line, width - 1))

        if footer:
            self.stdscr.addstr(min(len(body) + 3, height - 1), 0, footer[:width - 1], curses.A_BOLD)

        self.stdscr.refresh()
        curses.flushinp()
        return self.stdscr.getch()

    def render_subtitle(self, subtitle: str) -> None:
        self.stdscr.addstr(1, 0, subtitle + "\n")
            
    def _safe_addstr(self, text: str, attr: int = 0) -> None:
        """addstr that clips to the screen instead of crashing on small terminals."""
        height, width = self.stdscr.getmaxyx()
        y, _ = self.stdscr.getyx()
        if y >= height - 1:
            return
        lines = text.split("\n")
        clipped = "\n".join(clip_text(line, width - 1) for line in lines)
        try:
            self.stdscr.addstr(clipped, attr)
        except curses.error:
            pass

    def render_option_menu(self, title, subtitle, menu_items) -> MenuItem|None:
        selectable = [idx for idx, item in enumerate(menu_items) if not item.is_header]
        if self.selected_idx not in selectable:
            self.selected_idx = selectable[0]

        while True:
            self.stdscr.clear()
            self.render_title(title)
            self.render_subtitle(subtitle)

            number = 0
            for idx, item in enumerate(menu_items):
                if item.is_header:
                    if idx > 0:
                        self._safe_addstr("\n")
                    if item.label:
                        self._safe_addstr(f"{item.label}\n", curses.color_pair(1) | curses.A_BOLD)
                    continue

                number += 1
                display_text = item.label

                if isinstance(item.value, bool):
                    display_text = f"{item.label}: [{'ON' if item.value else 'OFF'}]"
                elif item.value is not None:
                    display_text += f": {item.value}"

                if idx == self.selected_idx:
                    self._safe_addstr(f"> {number}. {display_text}\n", curses.A_REVERSE)
                else:
                    self._safe_addstr(f"  {number}. {display_text}\n")

            description = menu_items[self.selected_idx].description
            if description:
                self._safe_addstr(f"\n{description}\n", curses.A_DIM)

            key = self.stdscr.getch()
            position = selectable.index(self.selected_idx)

            if key == curses.KEY_UP:
                self.selected_idx = selectable[(position - 1) % len(selectable)]
            elif key == curses.KEY_DOWN:
                self.selected_idx = selectable[(position + 1) % len(selectable)]
            elif key in [10, 13]:
                return menu_items[self.selected_idx]
            elif key == 27: #ESC
                return None

    def render_input_menu(self, title: str, prompt: str, value="") -> str:
        """
        Edits a string input in curses and returns the updated value.
        
        Args:
            title (str): Title to display above the input.
            prompt (str): Prompt to show before the input.
            value (str): Initial text to edit.
        
        Returns:
            str: The updated value, or '__ESC__' if ESC was pressed.
        """
        self.stdscr.clear()
        curses.curs_set(1)
        curses.noecho()

        # Print title and prompt
        self.render_title(title)
        self.stdscr.addstr(f"{prompt} (ESC to cancel):\n")

        input_buffer = list(value)
        cursor_pos = len(input_buffer)

        def redraw_input():
            y, _ = self.stdscr.getyx()
            self.stdscr.move(y, 0)
            self.stdscr.clrtoeol()
            self.stdscr.addstr(''.join(input_buffer))
            self.stdscr.move(y, cursor_pos)

        redraw_input()

        while True:
            key = self.stdscr.getch()

            if key == 27:  # ESC
                curses.curs_set(0)
                return "__ESC__"

            elif key in (10, 13):  # Enter
                break

            elif key in (8, 127, curses.KEY_BACKSPACE):
                if cursor_pos > 0:
                    cursor_pos -= 1
                    del input_buffer[cursor_pos]
                    redraw_input()

            elif key == curses.KEY_LEFT:
                if cursor_pos > 0:
                    cursor_pos -= 1
                    y, _ = self.stdscr.getyx()
                    self.stdscr.move(y, cursor_pos)

            elif key == curses.KEY_RIGHT:
                if cursor_pos < len(input_buffer):
                    cursor_pos += 1
                    y, _ = self.stdscr.getyx()
                    self.stdscr.move(y, cursor_pos)

            elif 0 <= key <= 255 and chr(key).isprintable():
                input_buffer.insert(cursor_pos, chr(key))
                cursor_pos += 1
                redraw_input()

        curses.curs_set(0)
        return ''.join(input_buffer).strip()
