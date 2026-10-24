"""This module contains helpers for managing the text shown after each action"""

from collections.abc import Iterator
from curses import A_NORMAL
from dataclasses import dataclass


@dataclass
class TextCell:
    text: str
    attr: int = A_NORMAL


type TextRow = list[TextCell]
type TextContent = list[TextRow]
type ColWidths = list[int]
type CellCoords = tuple[int, int]


class TextMatrix:
    def __init__(self, widths: ColWidths, cutoff_char: str) -> None:
        self.widths: ColWidths = widths
        self.n_cols: int = len(widths)
        self.content: TextContent = []
        self.cutoff_char = cutoff_char

    def create_row(self) -> TextRow:
        row = [TextCell("")] * self.n_cols
        self.content.append(row)
        return row

    def get_height(self) -> int:
        return len(self.content)

    def get_width(self) -> int:
        return sum(self.widths)

    def get_row(self, n: int) -> TextRow:
        return self.content[n]

    def get_rows(self) -> Iterator[TextRow]:
        yield from self.content

    def get_cell(self, i: int, j: int) -> tuple[str, int]:
        tc: TextCell = self.content[i][j]
        max_width = self.widths[j]

        if len(text := tc.text) > max_width:
            text = text[: max_width - 1] + self.cutoff_char
        else:
            text = text.ljust(max_width)

        return text, tc.attr

    def get_cell_start(self, i: int, j: int) -> CellCoords:
        return sum(self.widths[:i]), j
