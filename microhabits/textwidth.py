"""Helpers for measuring, shortening and wrapping text by the number of terminal columns it takes
up, rather than its number of characters. They differ for wide characters (CJK, most emoji take
two columns) and zero-width ones (combining accents, emoji joiners and variation selectors).
"""

import re

from wcwidth import wcswidth

CONTROL_CHAR_WIDTH = 2  # curses shows control characters as e.g. "^A"


def display_width(text: str) -> int:
    """Return the number of terminal columns `text` takes up."""
    width = wcswidth(text)
    if width >= 0:
        return width
    # wcswidth gives -1 if any character is a control character; measure piece by piece instead
    return sum(CONTROL_CHAR_WIDTH if (w := wcswidth(c)) < 0 else w for c in text)


def _fitting_length(text: str, width: int) -> int:
    """Return the length of the longest start of `text` that fits in `width` columns."""
    length = 0
    while length < len(text) and display_width(text[: length + 1]) <= width:
        length += 1
    # Don't split a character from the zero-width ones that modify it (accents, joiners, ...)
    while 0 < length < len(text) and display_width(text[length]) == 0:
        length -= 1
    return length


def shorten(text: str, width: int, placeholder: str = "") -> str:
    """Return `text` cut to fit in `width` columns, ending in `placeholder` if it was cut."""
    if display_width(text) <= width:
        return text
    room = width - display_width(placeholder)
    if room < 0:
        return ""
    return text[: _fitting_length(text, room)] + placeholder


def fit(text: str, width: int, placeholder: str = "") -> str:
    """Return `text` shortened as needed and padded with spaces to exactly `width` columns."""
    text = shorten(text, width, placeholder)
    return text + " " * (width - display_width(text))


def wrap(line: str, width: int) -> list[str]:
    """Word-wrap a single line (no newlines) to `width` columns. Leading indentation is kept,
    whitespace at wrap points is dropped and words longer than `width` are split."""
    lines: list[str] = []
    current = ""
    for token in re.findall(r"\s+|\S+", line.expandtabs()):
        if display_width(current + token) <= width:
            current += token
            continue
        if current:
            lines.append(current)
            current = ""
        if token.isspace():
            continue  # wrap point
        while display_width(token) > width:
            # Take at least one character so this always progresses, even if width < 2
            n = max(1, _fitting_length(token, width))
            lines.append(token[:n])
            token = token[n:]
        current = token
    if current or not lines:  # no extra empty line when the line ended at a wrap point
        lines.append(current)
    return lines
