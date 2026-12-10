"""Provides functionality to determine whether a habit is due on a given date
based on various scheduling criteria (weekdays, days of month, frequency)."""

import datetime
from typing import Literal, NotRequired, Optional, TypeAlias, TypedDict, cast, get_args

from .log import Log

DayName: TypeAlias = Literal[
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]


class DueCriteria(TypedDict):
    """Criteria for determining when a habit is due."""

    days_of_week: NotRequired[list[DayName]]
    days_of_month: NotRequired[list[int]]
    frequency: NotRequired[int]


type DueOn = Optional[DueCriteria]

DAY_NAMES: tuple[str, ...] = get_args(DayName)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(
        value, bool
    )  # YAML "yes" is a bool


def parse_due_on(raw: object, where: str) -> DueOn:
    """Validate a habit's "due_on" as read from the habits file and return it with weekday names
    lowercased. Raises ValueError, prefixed with `where`, if it is invalid."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(
            f'{where}: "due_on" must contain days_of_week, days_of_month and/or frequency'
        )
    if unknown := sorted(map(str, raw.keys() - DueCriteria.__annotations__.keys())):
        raise ValueError(f"{where}: unknown due_on key(s) {', '.join(unknown)}")

    due_on: DueCriteria = {}

    if (days := raw.get("days_of_week")) is not None:
        if not isinstance(days, list):
            raise ValueError(
                f'{where}: "days_of_week" must be a list, e.g. [monday, friday]'
            )
        if bad := [
            d for d in days if not (isinstance(d, str) and d.lower() in DAY_NAMES)
        ]:
            raise ValueError(f'{where}: "days_of_week" has invalid day(s) {bad}')
        due_on["days_of_week"] = cast(list[DayName], [d.lower() for d in days])

    if (days := raw.get("days_of_month")) is not None:
        if not isinstance(days, list):
            raise ValueError(f'{where}: "days_of_month" must be a list, e.g. [1, 15]')
        if bad := [d for d in days if not (_is_int(d) and 1 <= d <= 31)]:
            raise ValueError(
                f'{where}: "days_of_month" has invalid day(s) {bad}, expected 1-31'
            )
        due_on["days_of_month"] = days

    if (frequency := raw.get("frequency")) is not None:
        if not (_is_int(frequency) and frequency >= 0):
            raise ValueError(
                f'{where}: "frequency" must be a whole number of days (0 or more),'
                f" got {frequency!r}"
            )
        due_on["frequency"] = frequency

    return due_on


def check_due(log: Log, due_on: DueOn, selected_day: datetime.date) -> bool:
    """Determine if a habit is due on the selected day."""
    # pylint: disable=too-many-return-statements

    # Not due if a status is set
    if log.get_status(selected_day):
        return False

    # Always due if due_on has not been specified.
    # This is equivalent to saying default frequency=1
    if due_on is None:
        return True

    # Due if the selected day of week is one of the specified days
    if due_days_of_week := due_on.get("days_of_week"):
        if selected_day.strftime("%A").lower() in due_days_of_week:
            return True

    # Due if the selected day of month is one of the specified days
    if due_days_of_month := due_on.get("days_of_month"):
        if selected_day.day in due_days_of_month:
            return True

    # Frequency specifies the space between each day until due
    # "is not None", so frequency=0 reaches its case rather than being treated as unset
    if (specified_frequency := due_on.get("frequency")) is not None:
        match specified_frequency:
            case 0:  # Never due if frequency=0
                return False
            case 1:
                return True
            case _:
                if "COMPLETED" in log.n_days_before(selected_day, specified_frequency):
                    return False
                return True

    return False  # If none of the cases above apply
