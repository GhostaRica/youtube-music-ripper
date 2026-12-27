import curses
from typing import Callable

from menus.utils.helper import UiHelper
from menus.utils.text import clip_text

# (label shown to the user, function that downloads one song)
DownloadJob = tuple[str, Callable[[], None]]


def _failure_reason(error: Exception) -> str:
    return getattr(error, "reason", None) or str(error) or type(error).__name__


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
        failed: list[tuple[str, Callable[[], None], str]] = []

        for index, (label, job) in enumerate(pending, start=1):
            stdscr.clear()
            width = stdscr.getmaxyx()[1]
            helper.render_title("📥 Downloading songs...")
            stdscr.addstr(2, 0, clip_text(f"Currently downloading ({index}/{len(pending)}): {label}", width - 1))
            if failed:
                stdscr.addstr(3, 0, f"{len(failed)} failed so far"[:width - 1], curses.A_DIM)
            stdscr.refresh()

            try:
                if job() == "skipped":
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
