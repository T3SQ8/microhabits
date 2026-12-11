"""Provides functionality to determine whether a habit is due on a given date
based on various scheduling criteria (weekdays, days of month, frequency, cooldown)."""

import datetime
import re
from typing import Literal, NotRequired, Optional, TypeAlias, TypedDict, get_args

from .log import Log

DayName: TypeAlias = Literal[
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]


class DueCriteria(TypedDict):
    """Criteria for determining when a habit is due. The habit is due if any of days_of_week,
    days_of_month or frequency matches, unless it was completed within the cooldown."""

    days_of_week: NotRequired[list[DayName]]
    days_of_month: NotRequired[list[int]]
    frequency: NotRequired[int]
    cooldown: NotRequired[int]


type DueOn = Optional[DueCriteria]

DAY_NAMES: tuple[DayName, ...] = get_args(DayName)

# Words accepted in "due", each standing for one or more weekdays
WEEKDAY_WORDS: dict[str, list[DayName]] = {
    **{day: [day] for day in DAY_NAMES},
    **{day[:3]: [day] for day in DAY_NAMES},
    "weekdays": list(DAY_NAMES[:5]),
    "weekends": list(DAY_NAMES[5:]),
}

DUE_EXAMPLES = (
    "daily, never, a weekday (monday, mon, weekdays, weekends),"
    " a day of the month (1st, 15th) or every N days"
)

_DAY_OF_MONTH = re.compile(r"(\d+)(st|nd|rd|th)?")
_EVERY = re.compile(r"every (\d+) days?|every (day)")
_DAYS = re.compile(r"(\d+) days?")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(
        value, bool
    )  # YAML "yes" is a bool


def _parse_rule(rule: object, due_on: DueCriteria, where: str) -> None:
    """Add one rule from "due" to due_on. Raises ValueError if it is not a rule."""
    text = " ".join(str(rule).lower().split())
    if isinstance(rule, bool) or not (_is_int(rule) or isinstance(rule, str)):
        text = ""  # e.g. "yes" or a nested list: never a valid rule

    if text == "daily":
        due_on["frequency"] = 1
    elif days := WEEKDAY_WORDS.get(text):
        weekdays = due_on.setdefault("days_of_week", [])
        weekdays.extend(d for d in days if d not in weekdays)
    elif (m := _DAY_OF_MONTH.fullmatch(text)) and 1 <= int(m[1]) <= 31:
        if int(m[1]) not in (month_days := due_on.setdefault("days_of_month", [])):
            month_days.append(int(m[1]))
    elif m := _EVERY.fullmatch(text):
        every = 1 if m[2] else int(m[1])
        if every < 1:
            raise ValueError(f'{where}: "{rule}" in "due" must be every 1 day or more')
        due_on["frequency"] = min(every, due_on.get("frequency", every))
    else:
        raise ValueError(
            f'{where}: "{rule}" in "due" is not a rule; expected {DUE_EXAMPLES}'
        )


def parse_due_on(habit: dict, where: str) -> DueOn:
    """Validate a habit's "due" and "cooldown" as read from the habits file and return them as
    DueCriteria, or None if the habit is simply due daily. "due" is one rule or a list of rules,
    any of which makes the habit due. Raises ValueError, prefixed with `where`, if invalid.
    """
    due, cooldown = habit.get("due"), habit.get("cooldown")
    if due is None and cooldown is None:
        return None

    due_on: DueCriteria = {}
    rules = due if isinstance(due, list) else ["daily" if due is None else due]
    if not rules:
        raise ValueError(f'{where}: "due" is empty; expected {DUE_EXAMPLES}')
    if "never" in (str(r).strip().lower() for r in rules):
        if len(rules) > 1:
            raise ValueError(f'{where}: "never" in "due" cannot be combined with rules')
        if cooldown is not None:
            raise ValueError(f'{where}: "cooldown" has no effect on a habit due never')
        return due_on  # no rules: never due
    for rule in rules:
        _parse_rule(rule, due_on, where)

    if cooldown is not None:
        m = _DAYS.fullmatch(" ".join(str(cooldown).lower().split()))
        days = cooldown if _is_int(cooldown) else int(m[1]) if m else None
        if days is None or isinstance(cooldown, bool) or days < 1:
            raise ValueError(
                f'{where}: "cooldown" must be a number of days, e.g. 14 days,'
                f" got {cooldown!r}"
            )
        due_on["cooldown"] = days

    return due_on


def _completed_within(log: Log, selected_day: datetime.date, days: int) -> bool:
    """Whether the habit was completed less than `days` days before selected_day."""
    return "COMPLETED" in log.n_days_before(selected_day, days)


def check_due(log: Log, due_on: DueOn, selected_day: datetime.date) -> bool:
    """Determine if a habit is due on the selected day."""
    # pylint: disable=too-many-return-statements

    # Not due if a status is set
    if log.get_status(selected_day):
        return False

    # Always due if "due" and "cooldown" have not been specified
    if due_on is None:
        return True

    # Not due again until the cooldown has passed since it was last completed, even if a rule
    # below matches
    if (cooldown := due_on.get("cooldown")) and _completed_within(
        log, selected_day, cooldown
    ):
        return False

    # Due if the selected day of week is one of the specified days
    if due_days_of_week := due_on.get("days_of_week"):
        if selected_day.strftime("%A").lower() in due_days_of_week:
            return True

    # Due if the selected day of month is one of the specified days
    if due_days_of_month := due_on.get("days_of_month"):
        if selected_day.day in due_days_of_month:
            return True

    # Due when it has not been completed in the last `frequency` days
    if frequency := due_on.get("frequency"):
        return not _completed_within(log, selected_day, frequency)

    return False  # If none of the cases above apply, e.g. due: never
