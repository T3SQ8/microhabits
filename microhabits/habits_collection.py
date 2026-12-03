"""Provides HabitsManager class for loading, managing, and logging habits and
their completion logs to and from YAML and CSV files."""

import csv
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from os import PathLike
from typing import Iterable, Self

import yaml

from .due_checker import parse_due_on
from .habit import Habit
from .log import STATUSES

LOG_DATE_FORMAT = "%Y-%m-%d"
LOG_FIELDS = ["date", "name", "status"]
# Statuses that may appear in the log; "no status" (None) is never written
LOG_STATUSES: tuple[str, ...] = tuple(s for s in STATUSES if s is not None)
HABIT_KEYS = {"name", "due_on", "file", "alias", "note"}


@dataclass
class HabitsManager:
    """Manages a collection of habits with persistence to files."""

    habits_file: str | PathLike
    log_file: str | PathLike
    habits: dict[str, Habit] = field(default_factory=dict)

    def get_habits(self) -> Iterable[Habit]:
        """Returns all defined habits."""
        return self.habits.values()

    def get_unhidden(self) -> list[Habit]:
        """Returns non-hidden habtis. By default, habits that appear in the log but not in the
        habits.yml file are marked as hidden."""
        return [habit for habit in self.get_habits() if not habit.hide_from_tui]

    def load_files(self) -> Self:
        """Loads habits and log files, then returns self."""
        self.load_habits_from_file()
        self.load_log_from_file()
        return self

    def load_habits_from_file(self) -> None:
        """Load habit definitions from a YAML file. A missing or empty file, or an empty
        "habits:" list, means there are no habits; the TUI then shows "(no habits)"."""
        try:
            with open(self.habits_file, "r", encoding="utf-8") as f:
                conf = yaml.safe_load(f) or {}
        except FileNotFoundError:
            return

        if not isinstance(conf, dict):
            raise ValueError(
                f'{self.habits_file}: expected a "habits:" list at the top level'
            )
        if unknown := sorted(map(str, conf.keys() - {"habits"})):
            raise ValueError(
                f"{self.habits_file}: unknown top-level key(s) {', '.join(unknown)};"
                ' expected only "habits:"'
            )
        habits = conf.get("habits") or []
        if not isinstance(habits, list):
            raise ValueError(f'{self.habits_file}: "habits" must be a list of habits')

        for i, habit in enumerate(habits, start=1):
            where = f"{self.habits_file}: habit {i}"
            if not isinstance(habit, dict):
                raise ValueError(
                    f'{where}: expected "name: ..." and other keys, got {habit!r}'
                )
            name = habit.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f'{where}: "name" must be non-empty text')
            where += f' ("{name}")'
            if unknown := sorted(habit.keys() - HABIT_KEYS):
                raise ValueError(f"{where}: unknown key(s) {', '.join(unknown)}")
            for key in ("file", "alias", "note"):
                if habit.get(key) is not None and not isinstance(habit[key], str):
                    raise ValueError(f'{where}: "{key}" must be text')
            if name in self.habits:
                raise ValueError(f"{where}: another habit already has this name")

            due_on = parse_due_on(habit.get("due_on"), where)  # None: due daily
            file = habit.get("file")
            alias = habit.get("alias")
            note = habit.get("note")
            self.habits[name] = Habit(name, due_on, file, alias, note=note)

    def load_log_from_file(self) -> None:
        """Load completion logs from a CSV file and apply to habits. A missing log file (e.g. on
        first run) means there is no history yet; it is created on save."""
        try:
            f = open(self.log_file, "r", encoding="utf-8", newline="")
        except FileNotFoundError:
            return

        with f:
            reader = csv.DictReader(f)
            # Columns are matched by name, so their order doesn't matter, but any other column
            # would be dropped on save. None means the file is empty: no history yet.
            header = reader.fieldnames
            if header is not None and sorted(header) != sorted(LOG_FIELDS):
                raise ValueError(
                    f"{self.log_file}: line 1: expected the header {','.join(LOG_FIELDS)},"
                    f" got {','.join(header) or 'an empty line'}"
                )

            for entry in reader:
                name = entry["name"]
                status = entry["status"]
                try:
                    date = datetime.strptime(entry["date"], LOG_DATE_FORMAT).date()
                except ValueError:
                    raise ValueError(
                        f'{self.log_file}: line {reader.line_num}: invalid date "{entry["date"]}",'
                        " expected YYYY-MM-DD"
                    ) from None
                if status not in LOG_STATUSES:
                    problem = (
                        "missing status"
                        if status is None
                        else f'unknown status "{status}"'
                    )
                    raise ValueError(
                        f"{self.log_file}: line {reader.line_num}: {problem},"
                        f" expected one of {', '.join(LOG_STATUSES)}"
                    )

                if habit := self.habits.get(name):
                    habit.log.set_status(date, status)
                else:
                    # create habit if it exists in log but not in habits.yml, will be hidden tui but
                    # removing this section will delete the habits past logs next time it is saved
                    # to file
                    habit = Habit(
                        name=name, due_on={"frequency": 0}, hide_from_tui=True
                    )
                    habit.set_status(date, status)
                    self.habits[name] = habit

    def save_log_to_file(self) -> None:
        """Save all habit completion logs to a CSV file.

        Writes to a temporary file in the same directory and then atomically replaces the log,
        so a failure mid-write never leaves a truncated or empty log behind.
        """
        # Resolve symlinks so a symlinked log file is updated rather than replaced
        target = os.path.realpath(self.log_file)
        fd, tmp_path = tempfile.mkstemp(
            dir=os.path.dirname(target), prefix=".log-", suffix=".csv.tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
                writer.writeheader()
                for name, habit in self.habits.items():
                    for date, status in habit.log.statuses.items():
                        if status is not None:
                            writer.writerow(
                                {
                                    "date": date.strftime(LOG_DATE_FORMAT),
                                    "name": name,
                                    "status": status,
                                }
                            )
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(target):
                shutil.copymode(target, tmp_path)  # mkstemp creates files as 0600
            os.replace(tmp_path, target)
        except BaseException:
            os.unlink(tmp_path)
            raise
