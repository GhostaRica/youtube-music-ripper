#!/usr/bin/env python3
"""
Builds release notes from the commit messages since the previous tag.

Usage: release_notes.py <tag> [owner/repo]

Commits are grouped by their prefix ("feat:", "fix:", ...). Anything
without a recognised prefix goes under "Other changes".
"""

import re
import subprocess
import sys

SECTIONS = {
    "feat": "✨ New features",
    "fix": "🐛 Bug fixes",
    "perf": "⚡ Performance",
}
OTHER = "🔧 Other changes"

# "feat: x", "fix(ui): x", "Chore: x", "feat!: x"
PREFIX = re.compile(r"^(?P<type>[A-Za-z]+)(?:\([^)]*\))?!?:\s*(?P<desc>.+)$")

# Commits that only bump the app's own version say nothing about the release.
SKIP = re.compile(r"^(?:chore:\s*)?(?:version bump|bump version)\b", re.IGNORECASE)


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True, stderr=subprocess.DEVNULL).strip()


def previous_tag(tag: str) -> str | None:
    try:
        return git("describe", "--tags", "--abbrev=0", "--match", "v*", f"{tag}^")
    except subprocess.CalledProcessError:
        return None  # First release.


def build_notes(tag: str, repo: str | None) -> str:
    prev = previous_tag(tag)
    rev_range = f"{prev}..{tag}" if prev else tag

    log = git("log", "--no-merges", "--format=%h%x1f%s", rev_range)
    grouped: dict[str, list[str]] = {}

    for line in filter(None, log.splitlines()):
        short_hash, subject = line.split("\x1f", 1)
        if SKIP.match(subject):
            continue

        match = PREFIX.match(subject)
        if match:
            section = SECTIONS.get(match["type"].lower(), OTHER)
            description = match["desc"]
        else:
            section, description = OTHER, subject

        description = description[0].upper() + description[1:]
        grouped.setdefault(section, []).append(f"- {description} ({short_hash})")

    parts = []
    for section in [*SECTIONS.values(), OTHER]:
        if section in grouped:
            parts.append(f"## {section}\n\n" + "\n".join(grouped[section]))

    if not parts:
        parts.append("No notable changes.")

    if repo and prev:
        parts.append(f"**Full changelog**: https://github.com/{repo}/compare/{prev}...{tag}")

    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: release_notes.py <tag> [owner/repo]")
    print(build_notes(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None), end="")
