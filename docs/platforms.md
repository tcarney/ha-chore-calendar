# Calendar, todo, and hide completed

How the calendar and todo entities derive their contents from coordinator data, what the todo entity accepts, and how the completed-items cutoff works. Read this before changing `calendar.py`, `todo.py`, or `hide_completed_items`. Status and anchor rules are in [chore lifecycle](chore-lifecycle.md).

## Entity model

The diagram shows the entities of one list, named after an example list called "Daily chores".

```mermaid
flowchart TD
    entry["Config entry: Daily chores"] --> device["Device: Daily chores (service)"]
    device --> cal["calendar.daily_chores: the list"]
    device --> todo["todo.daily_chores: the list's chores"]
    device --> sensor["sensor.daily_chores_morning_medicine: one per chore, state is the status"]
```

The device has type `DeviceEntryType.SERVICE`. The unique IDs are `{entry_id}` for the calendar, `{entry_id}_todo` for the todo, and `{entry_id}_{uid}` for a sensor, where `uid` is the chore's UUID. The sensor platform adds a sensor for each new chore and removes the sensor of a deleted chore on every coordinator update.

Single-chore actions find the chore from a sensor's unique ID. A calendar or todo entity ID needs the `item` argument.

## Calendar

The calendar entity generates events from chore data on each query. It stores none. A query returns these events:

- **Last completed**: a zero-duration event at `last_completed`, hidden when `last_completed` precedes the list's `completed_cleared_at` cutoff.
- **Operative due**: a zero-duration event at the current period's `due_at` (pinned and skip-aware). Once the current period is completed and its due time has passed, the event moves to the next occurrence.
- **Future occurrences** (scheduled chores only): every grid occurrence in the queried window beyond the operative marker, flattened per the Home Assistant calendar contract. Each series instance carries `uid`, the series `rrule`, and a `recurrence_id` in the compact `local_calendar` form (`20260615T080000`, floating local time). A skip-shifted marker that is off the grid carries neither `rrule` nor `recurrence_id`. Interval and oneshot chores have no grid and keep a single due event.

Every event is a point-in-time marker, because a span would render a long `grace_period` as a multi-day block. The default `state` logic needs `event.start <= now < event.end`, which a zero-duration event never satisfies, so the entity overrides `state`. It reads `on` while any chore in the list is `due` or `overdue`, and `off` otherwise.

The coordinator calls the calendar's `async_update_event_listeners` after every refresh, because the calendar dashboard caches events client-side and does not refetch on `state_changed`.

## Todo

The todo entity maps `pending`, `due`, and `overdue` chores to `needs_action` and `completed` chores to `completed`. It sorts overdue, due, pending, then completed, each group by due date ascending. It advertises `CREATE_TODO_ITEM | UPDATE_TODO_ITEM | SET_DESCRIPTION_ON_ITEM | SET_DUE_DATETIME_ON_ITEM`.

### Item writes

Home Assistant always submits the full `TodoItem` on update (the card's edit dialog sends the whole form), so the handler compares each field with what `todo_items` reported and applies only real changes. Per field:

- **`status`** goes through the shared complete and uncomplete helpers, the same as `complete_item` and `uncomplete_item`.
- **`rename` and `description`** are written straight onto the chore. An empty description clears it, as in `update_item`.
- **`due_datetime`** reschedules the current occurrence and never the series. Schedule edits stay in `chore_calendar.update_item`.
  - *Oneshot*: writes `due_datetime` directly, because the occurrence is the series. `null` makes the chore unscheduled. Setting a due date on a terminal-completed oneshot reopens it, as `update_item` does.
  - *Scheduled and interval*: sets the `skipped_until` override. `null` releases an active override (the "undo skip" path). With no override active, the clear is rejected, because the due date derives from the schedule and would snap back in the UI. Due edits on a terminal series (`until` or `count` exhausted) are rejected.
  - As built, the handler writes a rename or description change to the chore before it validates the due edit. When the due edit is rejected, the rename stays in memory without being saved, and the next save of any chore in the list writes it.
  - A due edit submitted with a completion is applied after it for recurring chores, so "done, and next one at X" holds however the completion resolved the prior skip. For a oneshot the due date is written first, because a due edit after the terminal completion would reopen it.
- **`todo.add_item`** creates a oneshot chore. `persist` defaults to false, so `hide_completed_items` deletes a todo-created oneshot after completion. Creation uses `async_register_chore`, the same helper as `create_item`, so `chore_calendar_item_created` fires with the identical payload, carrying the list's calendar entity as `entity_id`.

### What an item shows

A skip-deferred chore reads `completed` (dormant), but its todo item carries `due = skipped_until`. "Deferred until X" is what the row means, and exposing the date lets the native card move or clear the skip. A genuinely done item carries no due date.

### Features left off

- `SET_DUE_DATE_ON_ITEM` (date only) stays off. Every reported due is a datetime, and accepting a bare date would mean inventing a time of day.
- `DELETE_TODO_ITEM` stays off, because a delete is ambiguous between one occurrence and the series (see [Hide completed](#hide-completed)).

## Hide completed

`hide_completed_items` sets a per-list visibility cutoff, `completed_cleared_at`, and hides items whose `last_completed` precedes it. A true "delete completed" is infeasible for recurring chores, whose `last_completed` must stay for status computation. The cutoff works like this:

- **Filtering** applies in `_make_completed_event` (calendar) and `todo_items` (todo). `last_completed` is never modified, so `compute_status`, history, and the per-chore sensors are unaffected. Items completed after the cutoff (the next cycle of a recurring chore, or a re-completed oneshot) reappear.
- **The `persist` option** sits on every chore type (default `false`) and controls whether a finished chore is deleted on the cutoff sweep. Finished means a terminal-completed oneshot, or a recurring chore whose `until` or `count` series has ended (`terminal=true`). With `persist=false`, finished chores whose `last_completed < cleared_at` are removed from storage and fire `chore_calendar_item_deleted`. With `persist=true` they are hidden and can be reopened with `update_item`. A recurring chore that is only completed for the current cycle is never deleted. Only the `terminal` flag makes it eligible.
- **`get_items` returns `completed_cleared_at`** at the top level so the card can apply the filter client-side. It combines with the card's `completed_period` filter as AND, so the more restrictive one wins.
- **Native `todo.remove_completed_items` is unavailable.** The todo entity does not advertise `DELETE_TODO_ITEM`. Home Assistant's bulk-clear path would call `async_delete_todo_items` per uid, with no way to tell "permanently delete this chore" from "clear from the completed view", and the native card's "permanently deleted" warning would mislead for recurring chores. `chore_calendar.hide_completed_items` is the supported path.
