# Chore lifecycle

How a chore computes its status and anchor, and how completion, undo, streak, skip, and type conversion change it. Read this before changing anything in `custom_components/chore_calendar/models/` or the actions that call it. The [architecture overview](architecture.md) holds the status diagram and the window definitions. This document holds the per-type rules.

All chore types share `pending_at = anchor - pending_period` and `overdue_at = anchor + grace_period`. Both periods live on `BaseChore`. The subclass supplies only the anchor.

Before `pending_at` with no completion in the current cycle, the status depends on history. A chore with a previous completion reads `completed`, because the previous cycle stays satisfied until the next pending window opens. A never-completed chore reads `pending`, so it stays visible in upcoming-task views before its first cycle is due.

## Scheduled chores

A scheduled chore recurs on a calendar grid. Its rules:

- The recurrence is an RFC 5545 RRULE (`FREQ` limited to `DAILY`, `WEEKLY`, `MONTHLY`, or `YEARLY`) plus a `dtstart` anchor in floating local time. The model parses the rule once at construction and caches it. Each query re-anchors the cached rule with `rrule.replace(dtstart=...)`. Enumeration runs in naive local wall-clock time, so a daylight saving change reads as wall time.
- The grid is treated as bi-infinite, and `created_at` pinning governs the first valid period. `dtstart` does not.
- The period rolls forward at `pending_at`, and between occurrences the chore stays `completed` until the next occurrence's `pending_at`.
- **Never completed**: the anchor pins to the first occurrence at or after `created_at`, because the chore could not have been done before it existed. The chore runs `pending`, `due`, `overdue` against that period and stays `overdue` until the first completion. The cycle never rolls forward past a missed first period. A chore created after its scheduled time on the same day pins to the next occurrence, so it reads `pending` and not `due`.
- **Finite rules** (`UNTIL` or `COUNT`): completing or skipping past the final occurrence sets `terminal`. The chore reports `completed` permanently and the completed-items sweep deletes it unless `persist` is set. Uncompleting it, or updating the recurrence, reopens it.
- **Overdue pinning** (after the first completion): the model walks back from the candidate period to the earliest uncompleted period, using `last_completed` as the anchor. An overdue chore stays pinned to that period, and `next_due` does not advance until the chore is completed.
- **Missed occurrences** (`compute_missed_occurrences`): the uncompleted periods whose `overdue_at` has passed. The walk starts at the operative anchor and steps the grid while `period_due + grace_period <= now`. Every period after the anchor is uncompleted by construction, because the anchor is the oldest unsatisfied one. The list is empty unless the status is `overdue`, so a non-empty list and the `overdue` status are equivalent. The walk shares the 365-step guard (`PERIOD_WALK_LIMIT`) with the pinning walk-back. For interval and oneshot chores the list is the single operative due while overdue.
- **Upcoming due** (`compute_upcoming_due`, scheduled only): the grid occurrence after the last missed period, or `compute_next_due` when nothing is missed. It is the period currently pending, due, or still ahead. A completion before its pending window leaves `next_due` there. A completion inside the window satisfies it too, and `next_due` advances past it. The value is `None` when the series is terminal or the last missed period is the final occurrence of a finite rule.

The sensor exposes `missed_count`, `missed_occurrences` (the ten most recent, `MISSED_OCCURRENCES_LIMIT`, kept out of the recorder), and `upcoming_due`. `get_items` returns the same three fields.

## Interval chores

An interval chore recurs a fixed period after its last completion. Its rules:

- `due_at` is `last_completed` plus `interval` units of `freq` (`minutely` through `yearly`), stepped with `relativedelta` so month and year intervals follow the calendar.
- **Season window** (`bymonth`): out-of-season months are removed from the interval clock. Sub-monthly frequencies accumulate elapsed time only inside allowed months. Monthly counts allowed months only, with the day clamped. A completion in a closed month starts the clock at the next season opening. `yearly` reads as "once per `interval` years in the allowed month": an in-season completion steps `interval` years, and an out-of-season one resumes at the next opening without skipping a year. A plain "always in March" chore is better expressed as a scheduled chore.
- **Never completed**: the chore reports unscheduled `pending` with `next_due = None` and `due_range = None`. The cycle has no anchor until a first completion arrives from an action or a tag scan.
- **Lifecycle** (`until` or `count`): `until` ends the series once the season-filtered next due exceeds it. `count` ends it after N completions, read from the cross-type `completion_count`. Both set `terminal`, with the same `persist` sweep rules as the other types.

Both chore types define `count` as "ends after N occurrences", but the occurrences differ. An interval occurrence exists only once completed, so completing spends the count. A scheduled grid count is spent as the calendar advances, so a skipped or missed occurrence still counts.

## Oneshot chores

A oneshot chore has the same window math and no built-in recurrence. Its rules:

- `due_datetime` is optional. `None` is an unscheduled chore that reports `pending` (actionable, no action required) until `update_item` sets a date or the chore is completed directly.
- Completion sets the cross-type `terminal` flag and leaves `due_datetime` unchanged. `compute_status` returns `completed` while `terminal` is true, and `compute_due_range` and `compute_next_due` return `None`. `due_datetime` stays historically accurate (a never-scheduled completion stays `None`, and a scheduled one keeps its original date), and the status logic has one explicit signal for "this occurrence is satisfied".
- `update_item` can rewrite `due_datetime` at any time, including on a completed oneshot. Any change to `due_datetime` clears `terminal`, so the window math runs against the new anchor. This supports automations that compute the next occurrence externally. A new `due_datetime` whose `pending_at` is at or before `last_completed` keeps the chore `completed`, so a past date cannot reactivate it by accident.
- The default skip clears `due_datetime`, leaving the chore unscheduled. A skip with an explicit `until` uses the standard `skipped_until` anchor. As built, the default skip leaves an active `skipped_until` in place, so a chore skipped with `until` and then skipped again by default stays anchored at the earlier `until`.

## Completion and undo

Each chore has a one-level undo slot: `previous_last_completed` and `previous_last_completed_by`. A completion saves the prior `last_completed` and `last_completed_by` into the slot, and `uncomplete_item` restores them and clears the slot. There is no history log, and every completion refreshes the slot. Only the most recent completion can be restored. A second `uncomplete_item` is not rejected, though: it restores the empty slot, so `last_completed` becomes null and `completion_count` drops again.

A parallel `previous_skipped_until` slot holds any `skipped_until` value a completion cleared (see [Skip](#skip)). `uncomplete_item` restores it in the same step. It also clears `terminal`, so undoing a completion always reopens the cycle for every chore type.

## Streak

A scheduled chore stores `streak`, its count of consecutive on-time completions, and `previous_streak` as its undo slot. Interval and oneshot chores keep both at 0 and report no streak.

`apply_completion` judges a completion by the status at its timestamp, before recording it, so a backdated `completed_at` is judged at the time the work was done.

| Status at the completion timestamp | New `streak` |
| --- | --- |
| `pending` or `due`, at or after the pending window opens | `streak + 1` |
| `pending`, before the pending window (a never-completed chore) | unchanged |
| `overdue` | 0 |
| `completed` | unchanged |

The grace period is the only allowance for late work. A chore that may be finished late without a reset needs a grace period that covers the lateness. An `overdue` completion inside the next period's pending window also satisfies that period, so that period earns nothing.

Undo restores `previous_streak` and leaves the slot as it is, so a second undo leaves the streak unchanged.

Surfaces read `current_streak(now)`, which returns 0 while the chore is `overdue` and the stored value otherwise. A reset that happened while Home Assistant was down therefore shows on the first read. `skip_item`, a todo due-date edit, and `update_item` can move the anchor, so each calls `settle_streak(now)` first, which stores 0 for an `overdue` chore. A cross-type conversion resets both fields.

## Skip

`skip_item` reschedules a chore's current occurrence without touching `last_completed`, so the record of when the task was actually done stays accurate. The only argument is an optional `until`. With no `until`, the action delegates to the type's `apply_default_skip`. With an explicit `until`, it sets `skipped_until` to that datetime in either direction, and coerces a naive value to local time. It has no per-occurrence `range` or `recurrence_id`. Skipping a terminal chore of any type, or a completed oneshot, raises `ServiceValidationError`. The rules are:

- **`skipped_until` is the operative anchor**:
  - *Scheduled*: `pending_at = skipped_until - pending_period` and `overdue_at = skipped_until + grace_period`.
  - *Interval*: `due_at = skipped_until`, with the same window math.
  - *Oneshot*: the same window math when `until` is given, which overrides `due_datetime`. Without `until`, the default skip clears `due_datetime` and sets no anchor.
- **No new status.** A skipped chore reports `completed` while `now < pending_at` (scheduled, or oneshot with an explicit `until`) or `now < skipped_until` (interval). After that threshold it moves through `pending`, `due`, and `overdue` against the skipped anchor.
- **The override is unconditional.** While set, `skipped_until` holds in both directions (an earlier value is honored) and does not lapse when the natural cadence catches up. A completion (`apply_completion`), an explicit clear (the todo due date cleared), or a schedule change through `update_item` releases it. A recurrence or `due_datetime` change resets it, because the override rescheduled the old occurrence. The override keeps `compute_next_due` pinned to `skipped_until` after the chore goes overdue, so the card's "overdue by" reading measures from `skipped_until + grace_period`. The natural anchor cannot overtake an override on its own. A scheduled chore pins to the oldest uncompleted period, and interval and oneshot anchors are fixed until completion.
- **Defaults when `until` is omitted** (`apply_default_skip`):
  - *Scheduled*: the next occurrence's period due strictly after now. The skip walks forward past the pinned overdue period so it cannot land in the past. Skipping while overdue therefore discards the missed run, the same as completing does.
  - *Interval*: `now + interval`, season-filtered.
  - *Oneshot*: clears `due_datetime`.
- **Missed occurrences start at `skipped_until`.** Periods between the natural anchor and the skip target were deferred, so they count as skipped and not missed. Once the skip target's grace period lapses, the missed walk runs from `skipped_until` along the natural grid.
- **A completion resolves the skip from its own time.** `apply_completion` keeps `skipped_until` only when it is later than the natural next due computed with the override lifted (`_skip_outlives_completion`). Otherwise the skip clears, and a terminal completion never keeps it. For a scheduled chore, an early completion (before the skipped occurrence's pending window) leaves the deferral in place, and an in-window completion satisfies the occurrence and clears it. Keeping the skip after an in-window completion would pin the chore at `skipped_until` as `completed` forever, because `last_completed >= pending_at` holds against the override, so the caller cannot choose. The pre-completion value always goes to `previous_skipped_until`, and `uncomplete_item` restores it.
- **Events**: the resulting transition fires `chore_calendar_status_changed` with `source=skip`. A skip whose transition is `completed` to `completed` fires nothing.
- **Scope**: per chore only. List-level skip is deferred.

## Cross-type conversion

`update_item` converts a chore in place when it receives a sub-dict for a type other than the chore's current type. The action builds the target chore from `_convert_chore_type`, which copies only identity and assignment fields: `uid`, name, description, tag trigger, assignees, `created_at`, and the pending and grace windows. The schedule is rebuilt from the new selector.

Completion history (`last_completed`, `last_completed_by`, `completion_count`), the undo slots, `terminal`, and any active skip are dropped, so the converted chore starts a fresh cycle. These values carry no meaning across schedule types. An interval chore anchors its next due on `last_completed`, so a stale timestamp would read as immediately overdue, and a carried `completion_count` could end a new `count` series early.

Only one type sub-dict is accepted per call. Converting to a oneshot requires a `due_datetime` key, which may be `null` for an unscheduled oneshot. Without it the conversion would silently wipe the recurrence. This mirrors the "requires `frequency`" guard on scheduled and interval conversions.

## Event sources

Status-changed events carry a `source` field. Payloads and the `source` table are in the [automations reference](automations.md#events).

The coordinator keeps per-uid source overrides in `_pending_sources`. Writers set one with `mark_source(uid, source)`, and the next refresh consumes it exactly once. The coordinator drops pending sources after each refresh whether or not a transition fired, so an action that does not flip the status cannot label a later schedule-driven transition.

`chore_calendar_item_created` fires from `async_register_chore` after the chore is persisted and the coordinator has refreshed, for both `create_item` and `todo.add_item`. `chore_calendar_item_deleted` fires on every actual storage deletion: `delete_item` and the `persist=false` sweep in `hide_completed_items`.
