"""
Command-line interface for microhabit. Parses command-line arguments, determines default
configurations based on XDG Base Directory specification and launches TUI.
"""

import argparse
import sys
from curses import wrapper
from os import getenv
from pathlib import Path

import yaml
from filelock import FileLock, Timeout

from .habits_collection import HabitsManager
from .options import OptionsManager
from .tui import run

XDG_CONFIG_HOME = Path(getenv("XDG_CONFIG_HOME", default=Path.home() / ".config"))
XDG_DATA_HOME = Path(getenv("XDG_DATA_HOME", default=Path.home() / ".local/share"))

DEFAULT_HABITS_FILE = XDG_CONFIG_HOME / "microhabits/habits.yml"
DEFAULT_LOG_FILE = XDG_DATA_HOME / "microhabits/log.csv"
DEFAULT_CONF_FILE = XDG_CONFIG_HOME / "microhabits/options.yml"


def _describe_config_error(e: Exception) -> str:
    """Return a one-line description of an error raised while loading config files."""
    if isinstance(e, yaml.MarkedYAMLError) and e.problem_mark is not None:
        mark = e.problem_mark
        return (
            f"{mark.name}: line {mark.line + 1}, column {mark.column + 1}: {e.problem}"
        )
    return str(e)


def main():
    """
    Entry point for command-line interface. Parses command-line arguments, determines default
    configurations based on XDG Base Directory specification and launches TUI. Ensures that only one
    instance runs at a time by acquiring a file lock and exits with a non-zero status if another
    instance is already active.
    """
    parser = argparse.ArgumentParser(
        description="minimalistic habit tracker",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,  # prints defaults in help message
    )

    parser.add_argument(
        "-f",
        "--file",
        metavar="FILE",
        dest="habits_file",
        type=Path,
        default=DEFAULT_HABITS_FILE,
        help="specify the habits file in YAML format",
    )
    parser.add_argument(
        "-c",
        "--conf",
        metavar="FILE",
        dest="conf_file",
        type=Path,
        default=DEFAULT_CONF_FILE,
        help="specify the options file in YAML format",
    )
    parser.add_argument(
        "-l",
        "--log",
        metavar="FILE",
        dest="log_file",
        type=Path,
        default=DEFAULT_LOG_FILE,
        help="specify CSV file for logging activity",
    )

    args = parser.parse_args()

    # Lock next to the log (the only file written) so each user, and each log, gets its own lock.
    # Resolve symlinks so a symlinked log shares its target's lock. Hidden, as it outlives the run.
    log_path = args.log_file.resolve()
    lock_path = log_path.with_name(f".{log_path.name}.lock")
    log_path.parent.mkdir(parents=True, exist_ok=True)  # may not exist yet on first run

    try:
        with FileLock(lock_path, timeout=0):
            try:
                habits = HabitsManager(args.habits_file, args.log_file).load_files()
                options: OptionsManager = OptionsManager().load_conf_file(
                    args.conf_file,
                    # Only the default options file is optional; a missing "-c FILE" is an error
                    missing_ok=args.conf_file == DEFAULT_CONF_FILE,
                )
            except (OSError, ValueError, yaml.YAMLError) as e:
                # Invalid or unreadable config: one line instead of a traceback
                print(f"microhabits: {_describe_config_error(e)}", file=sys.stderr)
                sys.exit(2)
            try:
                wrapper(lambda stdscr: run(stdscr, habits, options))
            finally:
                # Save even if the TUI crashed or was interrupted (e.g. Ctrl-C)
                habits.save_log_to_file()
    except Timeout:
        print(
            f'Another instance is already using "{log_path}". Exiting.', file=sys.stderr
        )
        sys.exit(1)
    except KeyboardInterrupt:
        # Ctrl-C: the log has already been saved above, so just exit quietly
        sys.exit(130)  # the usual exit status for a program stopped by Ctrl-C


if __name__ == "__main__":
    main()
