# Chore Calendar automations reference

Every chore option, sensor attribute, action, and event that Chore Calendar exposes to automations, scripts, and **Developer tools**. For setup and everyday use from the dashboard card, see the [README](../README.md).

## Targeting a chore

Actions that act on one chore accept either form:

- A chore sensor entity ID, such as `sensor.daily_chores_morning_medicine`. The chore is inferred from the sensor.
- A calendar entity ID plus `item`, the chore's name or its `uid` attribute.

Actions that act on a whole list (`create_item`, `hide_completed_items`, and `get_items`) take the calendar entity ID.

## Chore lifecycle

Every chore reports one of four statuses. The [chore types](#chore-types) differ only in how the next due date is computed.

| Status | Meaning |
| --- | --- |
| `pending` | Actionable but not yet due. An unscheduled chore (no due date set) also reports `pending`. |
| `due` | The chore is due now and waiting to be completed. |
| `overdue` | The grace period has passed without a completion. |
| `completed` | The chore has been completed for the current occurrence. |

A new chore starts in `pending` and stays there until its first occurrence becomes due. Once any completion is on record, the chore stays `completed` between occurrences and re-enters `pending` when its next pending window opens.

Once `overdue`, the chore is pinned: it stays on its earliest uncompleted occurrence, and the status and due date do not advance until the chore is completed. A single completion satisfies every missed occurrence and, when it lands inside the upcoming occurrence's pending window, that one too. Missed occurrences are counted up to one year back.

## Chore options

### Common options

These apply to all chore types:

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `chore_name` | yes | - | Display name for the chore. |
| `description` | no | - | Free-text detail, shown in the card's detail dialog and on calendar events. |
| `pending_period` | no | 3 hours | How long before the due time the chore reads as `pending` (upcoming, completable early). |
| `grace_period` | no | 1 hour | How long after the due time before the chore becomes `overdue`. |
| `trigger_entity` | no | - | A `tag.*` entity for NFC tap-to-complete. See [Tag triggers](../README.md#complete-chores-with-nfc-tags). |
| `assigned_to` | no | - | List of `person.*` entities assigned to the chore. Informational, shown in the card and in events. |

Set `pending_period: 0` to skip the `pending` state, so the chore goes straight from `completed` to `due`. This suits interval chores where an early window makes no sense, such as "every 90 days".

### Chore types

Scheduled and interval chores follow the same recurrence model. They differ in the anchor they recur from:

- **Scheduled chores** are anchored to the calendar grid. They recur every N units on fixed dates, whether or not the chore is ever completed. A new one becomes `due` on its first occurrence even before it has ever been done.
- **Interval chores** are anchored to the last completion. They recur N units after the chore was last done. A new one stays `pending` with no due date until its first completion starts the clock.
- **Oneshot chores** do not recur. They have an optional due date.

For example, the trash goes out every Tuesday, so it is scheduled. The water filter is replaced 90 days after the last change, so it is interval.

Pass exactly one of the `scheduled`, `interval`, or `oneshot` keys to `create_item`, holding that type's options.

### Scheduled options

Scheduled chores recur on a fixed calendar grid, with the same recurrence options as a calendar event's repeat rule.

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `frequency` | yes | - | The recurrence unit: `daily`, `weekly`, `monthly`, or `yearly`. |
| `interval` | no | `1` | Recur every N units (`weekly` with `2` means every 2 weeks). |
| `byday` | no | - | Days of the week (`mon` to `sun`). Monthly and yearly rules also accept an ordinal prefix (`-1fri` is the last Friday). |
| `bymonthday` | no | - | Days of the month (`15`, or `-1` for the last day). Monthly and yearly only. |
| `bysetpos` | no | - | Nth match of `byday` within the month (`-1` is last). Requires `byday`. Monthly and yearly only. |
| `bymonth` | no | - | Season window: only grid occurrences in these months (1 to 12) are valid. |
| `dtstart` | no | `08:00:00` | Time of day for every occurrence. Pass a full datetime when `interval` is above 1 to set which week (or month, or year) the series starts from. |
| `until` | no | - | The series ends after this date or datetime. Mutually exclusive with `count`. |
| `count` | no | - | Ends the series after this many occurrences. Every calendar occurrence counts, completed or not. Mutually exclusive with `until`. |
| `persist` | no | `false` | Keep the chore once the series ends. Otherwise `hide_completed_items` deletes it. |

The rule is stored as an RFC 5545 RRULE, and the calendar entity shows every future occurrence in the queried window.

A never-completed scheduled chore starts on the first occurrence at or after its creation time. Creating a chore after today's occurrence starts it on the next one, so the chore reads `pending`. If that first occurrence is missed, the chore stays `overdue` until completed.

With `until` or `count`, completing (or skipping past) the final occurrence ends the series. The chore reports `completed` permanently and is deleted by the next `hide_completed_items` call unless `persist` is set. Uncompleting the final completion, or updating the recurrence, reopens it.

### Interval options

Interval chores recur a fixed interval after the last completion.

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `frequency` | yes | - | The recurrence unit: `minutely`, `hourly`, `daily`, `weekly`, `monthly`, or `yearly`. |
| `interval` | no | `1` | Recur N units after the last completion (`daily` with `5` means after 5 days). |
| `bymonth` | no | - | Season window: the interval clock only runs in these months. Out-of-season time does not count. |
| `until` | no | - | The series ends once the next due passes this. Mutually exclusive with `count`. |
| `count` | no | - | Ends the series after this many completions. Mutually exclusive with `until`. |
| `persist` | no | `false` | Keep the chore once the series ends. Otherwise `hide_completed_items` deletes it. |

Month and year intervals track the calendar: "after 3 months" from January 31 lands on April 30. A completion out of season starts the clock at the next season opening.

### Oneshot options

Oneshot chores have no built-in cadence, so the status never cycles from `completed` back to `pending` on its own. This suits chores whose due date comes from an external source, such as an automation.

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `due_datetime` | no | - | When the chore is due. Omit it to create an unscheduled chore. |
| `persist` | no | `false` | Keep the chore after completion so `update_item` can reactivate it with a new `due_datetime`. Otherwise `hide_completed_items` deletes it once completed. |

A oneshot without `due_datetime` reports `pending` until a date is set or the chore is completed. Writing a new `due_datetime` to a completed oneshot reactivates it. A `due_datetime` whose pending window starts at or before `last_completed` keeps the chore `completed`, which guards against reactivation by a past date.

## Sensor attributes

Each chore has a sensor whose state is the chore's status. The sensor carries these attributes:

| Attribute | Description |
| --- | --- |
| `uid` | Stable UUID assigned at creation. Use it as `item` when [targeting a chore](#targeting-a-chore) through the calendar entity. |
| `chore_type` | `scheduled`, `interval`, or `oneshot`. Change it with [`update_item`](#convert-between-chore-types). |
| `next_due` | When the chore is next due (ISO 8601). `null` for unscheduled chores. Stays on the pinned occurrence while `overdue`. While a skip is active, the deferred datetime. |
| `upcoming_due` | Scheduled chores only: the first uncompleted occurrence that is not yet missed. Equals `next_due` when nothing is missed. `null` for interval and oneshot chores. |
| `missed_count` | Number of uncompleted occurrences whose grace period has lapsed. Non-zero exactly when the chore is `overdue`. |
| `missed_occurrences` | The ten most recent missed occurrences (ISO 8601, oldest first). The earliest is always `next_due`. |
| `streak` | Scheduled chores only: the count of consecutive on-time completions. A completion while `pending` or `due` adds one. A repeat completion in an already-satisfied period, and a skip, leave it unchanged. It resets to 0 when the chore goes `overdue`, so a chore that may be finished late needs a grace period that covers the lateness. Absent on interval and oneshot sensors. |
| `last_completed` | When the chore was last completed (ISO 8601), or `null` if never completed. |
| `last_completed_by` | The `person.*` entity that completed the chore, or `null`. Set by `completed_by` on `complete_item`. |
| `trigger_entity` | The `tag.*` entity assigned to the chore, or `null`. |
| `assigned_to` | List of `person.*` entities assigned to the chore. |
| `schedule` | Human-readable description of the recurrence, as shown in the card (for example, "Last Friday at 9:00 AM"). |

## Actions

### `chore_calendar.create_item`

Adds a chore to a list. Takes the calendar entity ID, the [common options](#common-options), and one type key.

```yaml
# Scheduled chore: weekdays at 8 AM with an NFC tag trigger
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "Morning Medicine"
  scheduled:
    frequency: weekly
    byday: [mon, tue, wed, thu, fri]
    dtstart: "08:00:00"
  trigger_entity: tag.morning_medicine_nfc

# Scheduled chore: last Friday of every month
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "Deep-Clean the Kitchen"
  scheduled:
    frequency: monthly
    byday: [fri]
    bysetpos: [-1]
    dtstart: "09:00:00"

# Interval chore: 90 days after the last completion
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "Change Water Filter"
  interval:
    frequency: daily
    interval: 90
  grace_period:
    days: 14

# Interval chore: every 3 months, only October through March
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "Change Furnace Filter"
  interval:
    frequency: monthly
    interval: 3
    bymonth: [10, 11, 12, 1, 2, 3]

# Oneshot chore: single deadline with a 7-day pending window
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "File Taxes"
  oneshot:
    due_datetime: "2026-04-15T10:00:00-04:00"
  pending_period:
    days: 7

# Unscheduled oneshot: scheduled later with update_item
action: chore_calendar.create_item
data:
  entity_id: calendar.daily_chores
  chore_name: "Buy Milk"
  oneshot: {}
```

When a chore is created with a `trigger_entity`, the tag's last-scanned timestamp seeds `last_completed`, so you keep the most recent completion when migrating from a tag-based automation. The chore's initial status reflects that timestamp, typically `completed` for a recently scanned tag.

### `chore_calendar.complete_item`

Records a completion. `completed_at` defaults to now, and `completed_by` takes a `person.*` entity.

```yaml
# By sensor entity
action: chore_calendar.complete_item
data:
  entity_id: sensor.daily_chores_morning_medicine

# By calendar entity and item name or UID
action: chore_calendar.complete_item
data:
  entity_id: calendar.daily_chores
  item: "Morning Medicine"

# Record a completion at a specific time, for example when backfilling
action: chore_calendar.complete_item
data:
  entity_id: sensor.daily_chores_morning_medicine
  completed_at: "2026-04-20 07:30:00"
  completed_by: person.alice
```

The action records the completion without checking the chore's window. Completing an interval chore early resets its clock from the new `last_completed`. Completing a scheduled chore before its pending window opens records the completion in history but does not satisfy the upcoming occurrence, which still comes due on schedule.

An active [skip](#chore_calendarskip_item) is kept when its date is later than the next due the completion produces, and cleared otherwise. Uncompleting restores the skip.

### `chore_calendar.skip_item`

Defers a chore without recording a completion. `last_completed` is untouched, so a skip never counts as doing the chore. While a skip is in force, the chore reports `completed` and `next_due` becomes the deferred datetime. The pending window and grace period apply around the deferred datetime.

Provide `until` to pick the exact resume datetime, or omit it to use the type's default:

- **Scheduled chores**: the next occurrence.
- **Interval chores**: now plus the interval.
- **Oneshot chores**: clears `due_datetime`, leaving the chore unscheduled. Skipping a completed oneshot raises an error.

```yaml
# Skip the current occurrence using the type's default
action: chore_calendar.skip_item
data:
  entity_id: sensor.daily_chores_morning_medicine

# Defer until an explicit datetime
action: chore_calendar.skip_item
data:
  entity_id: calendar.daily_chores
  item: "Morning Medicine"
  until: "2026-04-28 09:00:00"
```

`until` works in both directions. A value earlier than the natural due pulls the occurrence forward ("do it tomorrow instead of Monday"), and skipping again with a new value moves an existing skip. Skipping past the final occurrence of an `until` or `count` series ends the series, and skipping a series that has already ended raises an error.

To undo a skip, skip again with a new `until`, or clear the item's due date from the native todo card to return to the normal schedule.

### `chore_calendar.uncomplete_item`

Reverts the most recent completion, for example after an accidental NFC tap. This is a one-level undo: it restores the previous `last_completed` and `last_completed_by`, or clears them when undoing the first completion. Uncompleting a chore that has never been completed raises an error.

```yaml
action: chore_calendar.uncomplete_item
data:
  entity_id: sensor.daily_chores_morning_medicine
```

The resulting `chore_calendar_status_changed` event carries `source: uncomplete`.

### `chore_calendar.update_item`

Changes a chore's options. Pass only the fields to change.

```yaml
action: chore_calendar.update_item
data:
  entity_id: sensor.daily_chores_morning_medicine
  chore_name: "Morning Vitamins"
  scheduled:
    dtstart: "07:30:00"
```

Passing any recurrence field (`frequency`, `byday`, `until`, and so on) replaces the repeat rule, and `frequency` is then required. `dtstart` and `persist` on their own keep the stored rule, as in the example. Updating the recurrence also reopens a chore whose `until` or `count` series had ended.

#### Convert between chore types

Passing the key for a different type converts the chore in place:

```yaml
# Convert an interval chore into a fixed-deadline oneshot
action: chore_calendar.update_item
data:
  entity_id: sensor.daily_chores_change_water_filter
  oneshot:
    due_datetime: "2026-05-01T09:00:00-04:00"
```

Conversion keeps the chore's `uid`, name, description, tag trigger, assignees, and pending and grace periods. It rebuilds the schedule from the new type's options and clears completion history (`last_completed` and the completion count) and any active skip. Pass one type key per call. Converting to a oneshot requires a `due_datetime` key, which may be `null` for an unscheduled oneshot.

### `chore_calendar.delete_item`

Deletes a chore from storage.

```yaml
action: chore_calendar.delete_item
data:
  entity_id: sensor.daily_chores_morning_medicine
```

### `chore_calendar.hide_completed_items`

Sets a per-list cutoff that hides completed items from the calendar and todo entities. Items completed before the cutoff are hidden. Their `last_completed` timestamps are kept, so recurring chores still compute their status and the next occurrence reappears on schedule.

The same call deletes finished chores that lack `persist`: completed oneshots, and recurring chores whose `until` or `count` series has ended. Each deletion fires `chore_calendar_item_deleted`.

```yaml
# Hide all completed items as of now
action: chore_calendar.hide_completed_items
data:
  entity_id: calendar.daily_chores

# Keep only items completed in the last 24 hours
action: chore_calendar.hide_completed_items
data:
  entity_id: calendar.daily_chores
  keep_for:
    hours: 24

# Hide everything completed before a specific date
action: chore_calendar.hide_completed_items
data:
  entity_id: calendar.daily_chores
  before: "2026-04-01 00:00:00"
```

`before` and `keep_for` are mutually exclusive. Omit both to use now as the cutoff.

### `chore_calendar.get_items`

Returns the chores in a list, optionally filtered by status.

```yaml
action: chore_calendar.get_items
data:
  entity_id: calendar.daily_chores
  status: overdue
response_variable: result
# result.items holds the matching chores.
```

Each item carries the [sensor attributes](#sensor-attributes) plus `chore_name`, `description`, `status`, and `schedule`. `streak` is always present and is `null` for interval and oneshot chores.

## Events

### `chore_calendar_status_changed`

Fired on each status transition. The `source` field says why the status changed, so automations can tell an action apart from schedule progression.

```yaml
event_type: chore_calendar_status_changed
data:
  uid: "01244b28-e604-11ee-a0a4-e45f0197c057"
  chore_name: "Morning Medicine"
  entity_id: "calendar.daily_chores"
  from_status: "pending"
  to_status: "due"
  next_due: "2026-03-23T08:00:00-04:00"
  assigned_to: ["person.alice"]
  source: "schedule"
```

| `source` | When fired |
| --- | --- |
| `schedule` | Time passed and the chore crossed its pending, due, or grace threshold. |
| `complete` | `complete_item`, or the todo item toggled to completed. |
| `uncomplete` | `uncomplete_item`, or the todo item toggled back to needs action. |
| `skip` | `skip_item`, or a due-date edit on the todo item. |
| `update` | `update_item`, or a todo rename or description edit, that changed the status. |
| `tag` | A tag scan completed the chore. |

A skip that leaves the status at `completed` (for example, deferring the next occurrence of a chore that was completed early) fires no event, because there is no transition. The new `next_due` still appears in the sensor's standard `state_changed` event.

### `chore_calendar_item_created`

Fired when `create_item` or `todo.add_item` adds a chore.

```yaml
event_type: chore_calendar_item_created
data:
  uid: "01244b28-e604-11ee-a0a4-e45f0197c057"
  chore_name: "Morning Medicine"
  chore_type: "scheduled"
  entity_id: "calendar.daily_chores"
  status: "pending"
  next_due: "2026-03-23T08:00:00-04:00"
  assigned_to: ["person.alice"]
```

`status` is the chore's status at creation, typically `pending`. A chore created with a recently scanned `trigger_entity` reports `completed`, as described under [`create_item`](#chore_calendarcreate_item).

### `chore_calendar_item_deleted`

Fired when `delete_item` removes a chore, or `hide_completed_items` deletes a finished chore that lacks `persist`.

```yaml
event_type: chore_calendar_item_deleted
data:
  uid: "01244b28-e604-11ee-a0a4-e45f0197c057"
  chore_name: "Morning Medicine"
  chore_type: "scheduled"
  entity_id: "calendar.daily_chores"
```
