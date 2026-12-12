# Storage

The file layout, stored fields, and migrations for one chore list. Read this before changing `store.py`, `BaseChore.to_dict`, or `BaseChore.from_dict`. The store loads the whole file into memory, keeps chores in a dictionary keyed by `uid`, and writes the file after every change.

The file is `.storage/chore_calendar.{entry_id}`, one per list. `async_remove_entry` deletes it when the entry is removed. The current version is 5.

The example below shows one chore of each type. It is illustrative and was not generated from a running instance.

```json
{
  "version": 5,
  "data": {
    "completed_cleared_at": null,
    "items": [
      {
        "uid": "01244b28-e604-11ee-a0a4-e45f0197c057",
        "chore_name": "Morning Medicine",
        "chore_type": "scheduled",
        "description": "Take with food.",
        "schedule": {
          "rrule": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
          "dtstart": "2026-03-01T08:00:00",
          "persist": false
        },
        "pending_period_mins": 180,
        "grace_period_mins": 60,
        "terminal": false,
        "completion_count": 12,
        "streak": 7,
        "previous_streak": 6,
        "trigger_tag_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        "assigned_to": ["person.alice"],
        "created_at": "2026-03-01T10:00:00+00:00",
        "last_completed": "2026-03-22T07:52:00+00:00",
        "last_completed_by": "person.alice",
        "skipped_until": null
      },
      {
        "uid": "7f3a9c12-b456-4def-8901-abcdef123456",
        "chore_name": "Change Furnace Filter",
        "chore_type": "interval",
        "description": null,
        "schedule": {
          "freq": "monthly",
          "interval": 3,
          "persist": false,
          "bymonth": [10, 11, 12, 1, 2, 3]
        },
        "pending_period_mins": 180,
        "grace_period_mins": 20160,
        "terminal": false,
        "completion_count": 2,
        "trigger_tag_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
        "assigned_to": [],
        "created_at": "2026-01-01T12:00:00+00:00",
        "last_completed": "2026-01-15T10:30:00+00:00",
        "last_completed_by": null,
        "skipped_until": null
      },
      {
        "uid": "c8d9e0f1-2345-6789-abcd-ef0123456789",
        "chore_name": "File Taxes",
        "chore_type": "oneshot",
        "description": null,
        "schedule": {
          "due_datetime": "2026-04-15T10:00:00-04:00",
          "persist": false
        },
        "pending_period_mins": 10080,
        "grace_period_mins": 0,
        "terminal": false,
        "completion_count": 0,
        "trigger_tag_id": null,
        "assigned_to": ["person.tom"],
        "created_at": "2026-03-15T09:00:00+00:00",
        "last_completed": null,
        "last_completed_by": null,
        "skipped_until": null
      }
    ]
  }
}
```

Each item also carries the undo-slot fields (`previous_last_completed`, `previous_last_completed_by`, `previous_skipped_until`), omitted above for brevity. The interval `schedule` keys `bymonth`, `until`, and `count` are serialized only when set. `persist` is a `BaseChore` field serialized inside each type's `schedule` sub-dict, and it is always present on all three types.

## Field notes

- **`streak` and `previous_streak`** are top-level item fields (default 0). Only scheduled chores change them (see [chore lifecycle](chore-lifecycle.md#streak)). Stores written before the fields existed load with both at 0, with no version bump.
- **`completed_cleared_at`** is a per-list field beside `items`. It holds the cutoff set by `hide_completed_items` (see [Hide completed](platforms.md#hide-completed)). A store that omits it loads with `null`, with no version bump.
- **`pending_period_mins` and `grace_period_mins`** are top-level item fields, because both windows apply to every chore type.
- **`terminal`** is a top-level item field (default `false`) added in version 3. It encodes "the current occurrence is satisfied and will not roll forward". `apply_completion` sets it for a oneshot, and `until` or `count` exhaustion sets it for the recurring types. Loading backfills stores written before the flag existed: a oneshot whose `last_completed` falls inside the current cycle's pending window loads with `terminal=true`. The earlier `previous_due_datetime` slot, used by a "synthesize due_datetime on completion" rule, was dropped with the flag and is ignored on load.

## Migrations

`store.py` migrates stores from version 2 onward, one step per version:

1. **Version 2 to 3** lifted `early_window_mins` and `grace_period_mins` out of each item's `schedule` dict to top-level keys, and renamed `early_window_mins` to `pending_period_mins`. An item without `early_window_mins` got the 3-hour default (`pending_period_mins: 180`) written explicitly.
2. **Version 3 to 4** rewrote scheduled schedules from `{time, active_days}` to `{rrule, dtstart}`, with the `dtstart` date anchored to `created_at`.
3. **Version 4 to 5** rewrote interval schedules from `{interval_mins}` to `{freq, interval}`, using the largest unit that divides the minutes exactly. This is lossless.

All other recurrence-era fields (`description`, `completion_count`, `persist`, and the interval season and lifecycle keys) load with defaults, and needed no further bump.

The migration helpers in `store.py` do not import live model code, so a migration keeps producing the same output as the models change.
