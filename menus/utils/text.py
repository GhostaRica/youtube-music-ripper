"""Text helpers that measure terminal columns, where e.g. Japanese characters take up two."""
import unicodedata


def char_width(char: str) -> int:
    if unicodedata.category(char) in ("Mn", "Me", "Cf"):
        return 0  # Combining marks and invisible formatting characters.
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def text_width(text: str) -> int:
    return sum(char_width(char) for char in text)


def clip_text(text: str, width: int) -> str:
    """The longest start of `text` that fits in `width` columns."""
    used = 0
    for index, char in enumerate(text):
        used += char_width(char)
        if used > width:
            return text[:index]
    return text


def wrap_text(text: str, width: int) -> list[str]:
    """Like textwrap.wrap, but `width` is in columns."""
    width = max(2, width)  # Room for at least one wide character.
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if text_width(candidate) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        while text_width(word) > width:
            part = clip_text(word, width)
            lines.append(part)
            word = word[len(part):]
        line = word
    if line:
        lines.append(line)
    return lines
