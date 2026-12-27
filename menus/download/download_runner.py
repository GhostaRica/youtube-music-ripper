import curses
from functools import partial
from typing import Callable, Optional

from Modules.youtube import DownloadProgress
from menus.utils.helper import UiHelper
from menus.utils.text import clip_text

# Downloads one song, reporting to the given callback. Returns "downloaded" or "skipped".
DownloadFunction = Callable[[DownloadProgress], str]
# (label shown to the user, function that downloads the song)
DownloadJob = tuple[str, DownloadFunction]

BAR_WIDTH = 40


def _failure_reason(error: Exception) -> str:
    return getattr(error, "reason", None) or str(error) or type(error).__name__


def _draw_progress(stdscr, status: str, fraction: Optional[float]) -> None:
    """Draws the current song's progress bar, with the status text below it."""
    width = stdscr.getmaxyx()[1]
    bar_width = max(1, min(BAR_WIDTH, width - 8))  # Leaves room for " 100%".
    filled = int(bar_width * (fraction or 0))
    percent = f"{int(fraction * 100):>4}%" if fraction is not None else ""

    try:
        stdscr.move(4, 0)
        stdscr.clrtoeol()
        stdscr.addstr(4, 0, "█" * filled, curses.color_pair(1))
        stdscr.addstr("░" * (bar_width - filled), curses.A_DIM)
        stdscr.addstr(percent)
        stdscr.move(5, 0)
        stdscr.clrtoeol()
        stdscr.addstr(5, 0, clip_text(status, width - 1), curses.A_DIM)
    except curses.error:
        pass  # The terminal is too small for the bar; the download still continues.
    stdscr.refresh()


def run_downloads(stdscr, jobs: list[DownloadJob]) -> None:
    """
    Runs every job, keeps going when one fails, then shows a summary
    with the option to retry the failed ones.
    """
    helper = UiHelper(stdscr)
    curses.curs_set(0)

    total = len(jobs)
    succeeded = 0
    skipped = 0
    pending = jobs

    while True:
        failed: list[tuple[str, DownloadFunction, str]] = []

        for index, (label, job) in enumerate(pending, start=1):
            stdscr.clear()
            width = stdscr.getmaxyx()[1]
            helper.render_title("📥 Downloading songs...")
            stdscr.addstr(2, 0, clip_text(f"Currently downloading ({index}/{len(pending)}): {label}", width - 1))
            if failed:
                stdscr.addstr(3, 0, f"{len(failed)} failed so far"[:width - 1], curses.A_DIM)
            stdscr.refresh()

            try:
                if job(partial(_draw_progress, stdscr)) == "skipped":
                    skipped += 1
            except Exception as e:  # One bad song shouldn't stop the rest.
                failed.append((label, job, _failure_reason(e)))

        succeeded += len(pending) - len(failed)
        skipped_note = f" ({skipped} skipped, already downloaded)" if skipped else ""

        if not failed:
            summary = f"All {total} songs done{skipped_note}." if succeeded == total else f"Done {succeeded}/{total} songs{skipped_note}."
            helper.render_message("📥 Download complete", [summary])
            return

        lines = [f"Done {succeeded}/{total} songs{skipped_note}. {len(failed)} failed:", ""]
        lines += [f"  ✗ {label} — {reason}" for label, _, reason in failed]

        key = helper.render_message(
            "📥 Download finished with errors",
            lines,
            footer="Press R to retry the failed songs, any other key to return.",
        )

        if key not in (ord("r"), ord("R")):
            return

        pending = [(label, job) for label, job, _ in failed]
