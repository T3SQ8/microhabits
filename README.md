A work in progress habit tracker.

Install by running `pipx install .` or `pipx install git+https://git.musse.me/musse/microhabits`.

# Habits file

Habits are read from `~/.config/microhabits/habits.yml` (or `$XDG_CONFIG_HOME/microhabits/habits.yml`).
See [`examples/example.yml`](examples/example.yml) for a full example.

```yaml
habits:
  - name: Water plants       # due daily

  - name: Laundry
    due: saturday

  - name: Backup
    due: [1st, 15th]

  - name: Call a friend
    due: weekends
    cooldown: 14 days
```

## When a habit is due

`due` is one rule or a list of rules. A habit is due on a day if **any** of its rules matches that day.

| Rule | Due |
| --- | --- |
| `daily` | Every day. This is the default when `due` is left out. |
| `never` | Never. Cannot be combined with other rules. |
| `monday`, `mon`, … | On that weekday. |
| `weekdays`, `weekends` | Monday to Friday, or Saturday and Sunday. |
| `1st`, `15th`, … | On that day of the month (plain numbers like `15` work too). A day a month doesn't have, such as `31st` in April, is skipped. |
| `every N days` | N days after it was last completed, e.g. `every 3 days` completed on the 7th is due again on the 10th. Due right away if it has never been completed. |

`cooldown: N days` makes a habit not due again until N days after it was last completed, even on a
day one of its rules matches. `due: weekends` with `cooldown: 14 days` completed on a Saturday is
not due again until the Saturday two weeks later.

A day you have already marked (completed, skipped or failed) is never due. Only completing a habit
counts towards `every N days` and `cooldown`; skipping or failing it does not.

# Credits

Inspired by
[Loop Habit Tracker](https://github.com/iSoron/uhabits)
and
[Harsh](https://github.com/wakatara/harsh).
