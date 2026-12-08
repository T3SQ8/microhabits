"""Contains functions ran via keyinds from TUI"""

# pylint: disable=missing-function-docstring

from __future__ import annotations

import curses
import inspect
import os
import subprocess
from datetime import timedelta
from functools import wraps
from typing import TYPE_CHECKING

from microhabits.options import OptionsManager

from .textwidth import shorten, wrap

if TYPE_CHECKING:
    from .tui import TuiState

EDITOR = os.getenv("EDITOR", "vi")


def keybind_handler(func):
    sig = inspect.signature(func)
    allowed = set(sig.parameters)

    @wraps(func)
    def wrapper(*args, **kwargs):
        filtered_kwargs = {k: v for k, v in kwargs.items() if k in allowed}
        return func(*args, **filtered_kwargs)

    return wrapper


def _move_vertical(tui: TuiState, distance: int):
    if tui.count():
        tui.selected_habit_idx = (tui.selected_habit_idx + distance) % tui.count()


def _move_horizontal(tui: TuiState, distance: int):
    tui.selected_date += timedelta(days=distance)


@keybind_handler
def move_up(*_, tui: TuiState):
    _move_vertical(tui, -1)


@keybind_handler
def move_down(*_, tui: TuiState):
    _move_vertical(tui, 1)


@keybind_handler
def move_left(*_, tui: TuiState):
    _move_horizontal(tui, -1)


@keybind_handler
def move_right(*_, tui: TuiState):
    _move_horizontal(tui, 1)


@keybind_handler
def move_top(*_, tui: TuiState):
    tui.selected_habit_idx = 0


@keybind_handler
def move_bottom(*_, tui: TuiState):
    tui.selected_habit_idx = max(0, tui.count() - 1)


@keybind_handler
def move_today(*_, tui: TuiState):
    tui.selected_date = tui.today


@keybind_handler
def halt(*_, tui: TuiState):
    tui.curses_loop = False


@keybind_handler
def next_status(*_, tui: TuiState):
    if habit := tui.get_selected_habit():
        habit.next_status(tui.selected_date)


@keybind_handler
def next_status_all(*_, tui: TuiState):
    if not (selected := tui.get_selected_habit()):
        return
    selected.next_status(tui.selected_date)
    wanted_status = selected.get_status(tui.selected_date)
    for habit in tui.get_habits():
        habit.set_status(tui.selected_date, wanted_status)


@keybind_handler
def toggle_hide_completed(*_, options: OptionsManager):
    options.toggle_option("hide_completed")


@keybind_handler
def toggle_show_aliases(*_, options: OptionsManager):
    options.toggle_option("show_alias")


@keybind_handler
def redraw(*_, stdscr):
    # After a resize the terminal may have dropped what was on screen, while curses assumes it
    # is still there and would only redraw changes; repaint everything instead.
    stdscr.clear()
    stdscr.refresh()


@keybind_handler
def open_in_editor(*_, tui: TuiState, stdscr):
    habit = tui.get_selected_habit()
    if habit and (file := habit.get_file()):
        subprocess.run([EDITOR, os.path.expanduser(file)], check=False)
    stdscr.clear()
    stdscr.refresh()


@keybind_handler
def show_note(*_, tui: TuiState, stdscr):
    habit = tui.get_selected_habit()
    if not (habit and habit.note):
        return
    note = habit.note

    screen_height, screen_width = stdscr.getmaxyx()
    popup_width = min(76, screen_width - 2)
    content_width = max(1, popup_width - 4)
    wrapped_note = [
        line
        for source_line in note.splitlines() or [""]
        for line in wrap(source_line, content_width)
    ]
    popup_height = min(len(wrapped_note) + 2, screen_height - 2)

    # Too small for a bordered popup with at least one line of text
    if popup_height < 3 or popup_width < 5:
        curses.beep()
        return

    visible_lines = max(1, popup_height - 2)
    top = (screen_height - popup_height) // 2
    left = (screen_width - popup_width) // 2

    window = curses.newwin(popup_height, popup_width, top, left)
    window.box()
    title = shorten(f" {habit.get_name()} ", popup_width - 4)
    window.addstr(0, 2, title, curses.A_BOLD)
    window.addstr(
        popup_height - 1, 2, " Up/Down scroll, any other key closes "[: popup_width - 4]
    )
    window.refresh()

    # Lines are wrapped to content_width, but curses may count some characters as wider (e.g. it
    # counts each part of a joined emoji like a family emoji). Curses counts at most 2 columns per
    # character, so this is wide enough that it never wraps a line onto the next row itself; any
    # excess is just not shown. The spare column keeps a full-width line on the last row out of
    # the pad's bottom-right cell, which makes curses raise an error.
    pad_width = max(content_width, 2 * max(map(len, wrapped_note))) + 1
    note_pad = curses.newpad(max(1, len(wrapped_note)), pad_width)
    for row, line in enumerate(wrapped_note):
        try:
            note_pad.addstr(row, 0, line)
        except curses.error:
            # The line is wider than measured (e.g. the terminal shows some characters wider
            # than expected); curses has written what fits, so leave it cut off.
            pass

    scroll = 0
    while True:
        note_pad.refresh(
            scroll,
            0,
            top + 1,
            left + 2,
            top + popup_height - 2,
            left + popup_width - 3,
        )
        key = stdscr.getkey()
        if key in ("KEY_UP", "k"):
            scroll = max(0, scroll - 1)
        elif key in ("KEY_DOWN", "j"):
            scroll = min(max(0, len(wrapped_note) - visible_lines), scroll + 1)
        else:
            break

    stdscr.clear()
    stdscr.refresh()
