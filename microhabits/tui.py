"""Provides curses TUI. Handles rendering a grid with dates and statuses, managing user input."""

import curses
import datetime
from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from . import keybinds
from .habit import Habit
from .habits_collection import HabitsManager
from .options import OptionsManager, TagsPosition
from .textmatrix import TextCell, TextMatrix
from .textwidth import display_width, shorten

# A day lasts until 03:00, so checking off habits just after midnight counts for the evening before
DAY_START = datetime.time(3, 0)
# How often to wake up while waiting for a key, to notice when the day changes
DAY_CHECK_INTERVAL_MS = 60_000

STATUSES_DISPLAY = {
    None: " ",
    "COMPLETED": "y",
    "SKIPPED": "s",
    "FAILED": "n",
}

KEYBINDS: dict[str, Callable] = {
    "KEY_UP": keybinds.move_up,
    "k": keybinds.move_up,
    "KEY_DOWN": keybinds.move_down,
    "j": keybinds.move_down,
    "KEY_LEFT": keybinds.move_left,
    "h": keybinds.move_left,
    "KEY_RIGHT": keybinds.move_right,
    "l": keybinds.move_right,
    " ": keybinds.next_status,
    "t": keybinds.move_today,
    "q": keybinds.halt,
    "H": keybinds.toggle_hide_completed,
    "A": keybinds.toggle_show_aliases,
    "g": keybinds.move_top,
    "G": keybinds.move_bottom,
    "E": keybinds.open_in_editor,
    "T": keybinds.show_note,
    "S": keybinds.next_status_all,
    "KEY_RESIZE": keybinds.redraw,  # sent by curses when the terminal is resized
}

type Position = tuple[int, int]
type RowSegment = tuple[str, int]
type Row = list[RowSegment]


class TextMatrixPad:
    def __init__(self, tm: TextMatrix) -> None:
        self.tm = tm
        self.pad: curses.window

    def display_at(self, pad_min: Position, screen_min: Position, screen_max: Position):
        height = self.tm.get_height() + 1
        width = self.tm.get_width() + 1

        self.pad = curses.newpad(height, width)

        for i in range(self.tm.get_height()):
            col = 0
            for j in range(len(self.tm.get_row(i))):
                text, attr = self.tm.get_cell(i, j)
                self.pad.addstr(i, col, text, attr)
                col += self.tm.widths[j]  # text fills its column exactly

        pminrow, pmincol = pad_min
        sminrow, smincol = screen_min
        smaxrow, smaxcol = screen_max
        self.pad.refresh(pminrow, pmincol, sminrow, smincol, smaxrow, smaxcol)


@dataclass
class OnScreenDate:
    date: datetime.date
    pretty_format: str

    def __post_init__(self) -> None:
        self.pretty_date: str = self.date.strftime(self.pretty_format)


def _current_day(now: datetime.datetime | None = None) -> datetime.date:
    """Return the date the habits are being tracked for: today, or yesterday before DAY_START."""
    now = now or datetime.datetime.now()
    return (now - timedelta(days=1)).date() if now.time() < DAY_START else now.date()


@dataclass
class TuiState:
    """Manages state of TUI."""

    days_back: int
    days_forward: int
    pretty_format: str
    tui_habits: list[Habit]
    today: datetime.date
    selected_date: datetime.date
    selected_habit_idx: int = 0
    curses_loop: bool = True

    def onscreen_dates(self) -> list[OnScreenDate]:
        return [
            OnScreenDate(self.selected_date + timedelta(days=delta), self.pretty_format)
            for delta in range(-self.days_back, self.days_forward + 1)
        ]

    def update_today(self) -> None:
        """Move `today` on once the day has changed, taking the selection along if it was on
        today; a selection on another date is left where it is."""
        new_today = _current_day()
        if new_today != self.today:
            if self.selected_date == self.today:
                self.selected_date = new_today
            self.today = new_today

    def get_selected_habit(self) -> Habit | None:
        """Return the selected habit, or None when there are no habits to show."""
        if not self.tui_habits:
            return None
        return self.tui_habits[self.selected_habit_idx]

    def get_habits(self) -> list[Habit]:
        return self.tui_habits

    def count(self) -> int:
        return len(self.tui_habits)


def _decide_onscreen_name(
    habit: Habit,
    show_alias: bool,
    width: int,
    cutoff_char: str,
    tags_position: TagsPosition = "end",
) -> str:
    """Return the habit's name (or alias) with a [f]/[n]/[f,n] tag for an attached file and/or
    note before or after it (`tags_position`), fitting in `width` columns with at least one
    column left blank before the toggles. Only the name is shortened, so the tag stays visible.
    """
    width -= 1  # keep a space between the name and the toggle column
    if show_alias:
        name = habit.get_alias_or_name()
    else:
        name = habit.get_name()

    tags = []
    if habit.get_file():
        tags.append("f")
    if habit.note:
        tags.append("n")

    tag = f"[{','.join(tags)}]" if tags else ""
    name = shorten(name, max(0, width - display_width(tag) - bool(tag)), cutoff_char)
    if not tag:
        return name
    return f"{tag} {name}" if tags_position == "start" else f"{name} {tag}"


def _decide_toggle(habit: Habit, date: datetime.date) -> str:
    if status := habit.get_status(date):
        toggle = f"[{STATUSES_DISPLAY[status]}]"
    elif habit.is_due(date):
        toggle = "[ ]"
    else:
        toggle = "[o]"
    return toggle


def _decide_attr(is_selected: bool, hide_completed: bool, is_due: bool) -> int:
    if hide_completed and not is_due:
        attr = curses.A_DIM
    else:
        attr = curses.A_BOLD
    if is_selected:
        attr |= curses.A_STANDOUT
    return attr


def _compute_scroll(selected: int, n_rows: int, visible: int, margin: int) -> int:
    """Return the first habit row to show in a window of `visible` rows so that the selected row
    is on screen, with up to `margin` rows below it, and without scrolling past the last row.
    """
    # A margin too large for the window would push the selection off screen
    margin = max(0, min(margin, (visible - 1) // 2))
    scroll = selected - visible + 1 + margin
    return max(0, min(scroll, n_rows - visible))


def _handle_keypress(key: str, tui: TuiState, options: OptionsManager, stdscr) -> None:
    if key in KEYBINDS:
        KEYBINDS[key](tui=tui, options=options, stdscr=stdscr)


def run(stdscr, habits_manager: HabitsManager, options: OptionsManager):
    """Start TUI."""
    today = _current_day()
    tui = TuiState(
        days_back=options.get("days_back"),
        days_forward=options.get("days_forward"),
        pretty_format=options.get("pretty_date_format"),
        tui_habits=habits_manager.get_unhidden(),
        today=today,
        selected_date=today,
    )

    curses.curs_set(0)  # hide cursor
    stdscr.refresh()  # needed so everything displays at program start without a keypress

    while tui.curses_loop:
        tui.update_today()

        max_name_length = options.get("name_cutoff")
        date_padding = options.get("date_padding")
        n_days_back = options.get("days_back")
        n_days_forward = options.get("days_forward")

        col_widths = [max_name_length] + [date_padding] * (
            n_days_back + n_days_forward + 1
        )

        # Create a text matrix and decide each columns width
        header_matrix = TextMatrix(
            col_widths, cutoff_char=options.get("name_cutoff_char")
        )

        # The habits matrix has the same column widths as the header matrix
        habits_matrix = deepcopy(header_matrix)

        # Create an indicator for the selected date on the topmost row
        header_matrix.create_row()[n_days_back + 1] = TextCell(
            "-" * date_padding, attr=curses.A_BOLD
        )

        # The row of dates to be shown
        dates_row = header_matrix.create_row()
        for i, date in enumerate(tui.onscreen_dates()):
            dates_row[1 + i] = TextCell(
                date.pretty_date,
                attr=curses.A_BOLD if date.date == tui.today else curses.A_NORMAL,
            )

        if not tui.tui_habits:
            habits_matrix.create_row()[0] = TextCell("(no habits)", attr=curses.A_DIM)

        for habit in tui.tui_habits:
            row = habits_matrix.create_row()
            onscreen_name = _decide_onscreen_name(
                habit,
                options.get("show_alias"),
                max_name_length,
                options.get("name_cutoff_char"),
                options.get("tags_position"),
            )
            is_selected = habit == tui.get_selected_habit()

            # The entire row shares the same attr, but each
            # button will have a different toggle per date
            attr = _decide_attr(
                is_selected=is_selected,
                hide_completed=options.get("hide_completed"),
                is_due=habit.is_due(tui.selected_date),
            )

            row[0] = TextCell(onscreen_name, attr=attr)
            for i, date in enumerate(tui.onscreen_dates()):
                row[i + 1] = TextCell(text=_decide_toggle(habit, date.date), attr=attr)

        # Refresh all pads at once.
        curses.update_lines_cols()  # detect screen resize

        y_max, x_max = (p - 1 for p in stdscr.getmaxyx())
        header_bottom = header_matrix.get_height() - 1
        scroll_margin = options.get("scroll_margin")

        visible = y_max - header_bottom  # habit rows that fit below the header

        if visible < 1:
            # Not even one habit row fits; keys still work, so "q" quits and resizing redraws
            stdscr.erase()
            if x_max > 0:  # never write the bottom-right cell, curses refuses it
                stdscr.addnstr(0, 0, "Terminal too small", x_max)
            stdscr.refresh()
        else:
            scroll = _compute_scroll(
                selected=tui.selected_habit_idx,
                n_rows=habits_matrix.get_height(),
                visible=visible,
                margin=scroll_margin,
            )
            TextMatrixPad(header_matrix).display_at(
                (0, 0), (0, 0), (header_bottom, x_max)
            )
            TextMatrixPad(habits_matrix).display_at(
                (scroll, 0), (header_bottom + 1, 0), (y_max, x_max)
            )

        # Wait for a key, but wake up periodically so a change of day is shown without one. The
        # timeout is only for this wait; other key reads (e.g. the note popup) keep blocking.
        stdscr.timeout(DAY_CHECK_INTERVAL_MS)
        try:
            key = stdscr.getkey()
        except curses.error:  # no key before the timeout
            continue
        finally:
            stdscr.timeout(-1)
        _handle_keypress(key, tui, options, stdscr)
