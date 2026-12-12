# Chore Calendar architecture

Chore Calendar is a Home Assistant custom integration plus a Lovelace card for household chores. Each chore list is one config entry. A chore is stored as timestamps, a schedule, and a `terminal` flag, and the integration computes its status (`pending`, `due`, `overdue`, or `completed`) on every read, then publishes it through sensor, calendar, and todo entities and three events. This document describes the system as built. It names the parts, says who owns what, traces the main flows, and gives the reasons behind the decisions, for someone about to change the integration or the card. Setup and card options are in the [README](../README.md). Action arguments, sensor attributes, and event payloads are in the [automations reference](automations.md). Mechanics are in the documents listed under [Feature details](#feature-details).

## Principles

- **Store timestamps, compute status.** The store holds `created_at`, `last_completed`, `skipped_until`, the schedule, and one status input, `terminal`, which marks a finished series and forces `completed`. Every other status is a function of those fields and the current time, so a restart or a period when Home Assistant was down needs no catch-up. The streak is the one stored counter, and [chore lifecycle](chore-lifecycle.md#streak) explains how a read corrects it after downtime.
- **Every write ends with a coordinator refresh.** Actions, todo edits, and tag scans all save to the store and then refresh the coordinator, so entities and events never lag a write.
- **One list is one config entry.** Each entry has its own store file, coordinator, entities, and tag listener, so lists cannot affect each other. This matches `local_calendar` and `local_todo`.
- **The public interface says "item" and the internals say "chore".** Actions and events use `item` (`create_item`, `complete_item`) to match the `todo` platform. Models use `chore` (`BaseChore`, `ScheduledChore`, `IntervalChore`, `OneshotChore`). The domain is `chore_calendar`.

## Features

| Feature | What it does |
|---|---|
| Chore types | Scheduled (RRULE grid), interval (period after the last completion), and oneshot (single due date) |
| Status tracking | Four statuses from one set of pending and grace windows shared by all types |
| Tag completion | A scanned NFC tag completes the chores linked to it |
| Skip | Moves the current occurrence without recording a completion |
| Completion undo and streak | One-level undo per chore; scheduled chores count consecutive on-time completions |
| Hide completed | A per-list cutoff hides old completions and deletes finished chores that are not persisted |
| Entities | One calendar and one todo entity per list, one sensor per chore |
| Events | Created, deleted, and status-changed events for automations |
| Lovelace card | A timeline of chores from one or more lists, with detail, edit, complete, and skip dialogs |

## Architecture

The diagram shows the parts of the integration and the direction data moves. Three writers change chores in the store. The coordinator reads the store, and the entities and status events derive from the coordinator. The card writes through the same actions as automations, and reads through `get_items`, which reads the store directly. Both action nodes belong to the Actions row in [Components](#components).

```mermaid
flowchart LR
    tagevent["tag_scanned event"] --> tags["Tag listener"]
    subgraph writers["Writers"]
        actions["Write actions"]
        todowrite["Todo entity writes"]
        tags
    end
    writers -->|save chore| store[("Store: one file per list")]
    writers -->|created and deleted events| bus["Event bus"]
    store -->|all chores| coord["Coordinator"]
    coord -->|status_changed events| bus
    coord --> sensor["Sensor entities"]
    coord --> cal["Calendar entity"]
    coord --> todoread["Todo entity"]
    card["Lovelace card"] -->|create, update, complete, uncomplete, skip| actions
    card -->|get_items| getitems["get_items action"]
    getitems -->|read chores and cutoff| store
    cal -.->|state_changed| card
```

The coordinator re-evaluates every chore every 60 seconds and after each write. It fires `chore_calendar_status_changed` when a status differs from the previous evaluation. The writers fire the created and deleted events themselves.

## Components

| Component | Technology | Responsibility |
|---|---|---|
| Setup (`__init__.py`) | Home Assistant config entry | Registers the actions once, serves the card file, registers it as a Lovelace resource, builds the per-list device, and starts the tag listener per entry |
| Config flow (`config_flow.py`) | Config flow | Creates a list from a name, and renames it on reconfigure. The lowercase name at creation is the unique ID, and a rename keeps it |
| Chore models (`models/`) | Python dataclasses | Status, anchor, completion, skip, streak, and serialization for each chore type |
| Recurrence selector (`recurrence.py`) | Python, `ical` | Validates the structured recurrence fields of `create_item` and `update_item`, builds the RRULE, and converts a stored schedule back to those fields for the card |
| Store (`store.py`) | Home Assistant `Store`, JSON | Loads and saves one list's chores, migrates old versions, and holds the completed-items cutoff |
| Coordinator (`coordinator.py`) | `DataUpdateCoordinator`, 60 s | Evaluates all chores, fires status events, and tells the calendar dashboard to refetch |
| Shared helpers (`actions.py`) | Python | Create-and-announce, complete, uncomplete, the completed-items sweep, and tag-to-entity lookup, shared by the three writers |
| Actions (`services.py`, `services.yaml`) | Home Assistant actions | Resolves an entity to its list and chore, then applies the change |
| Tag listener (`triggers.py`) | Event bus listener | Matches `tag_scanned` events to chores and completes them |
| Platforms (`calendar.py`, `todo.py`, `sensor.py`) | Home Assistant entities | Present coordinator data as entities, and accept todo writes |
| Diagnostics (`diagnostics.py`) | Diagnostics download | Dumps each chore with person entity IDs redacted |
| Card (`card/`) | TypeScript, Lit, Rollup | Renders the timeline and dialogs. The build copies the bundle to `custom_components/chore_calendar/www/` |

## Systems of record

| Data | Owner | Notes |
|---|---|---|
| Chores and the completed-items cutoff | `.storage/chore_calendar.{entry_id}`, through the store | Saved after every change, and deleted when the entry is removed |
| Chore status, next due, missed occurrences | Nothing | Derived on each read from the stored fields |
| Calendar events | Nothing | Generated per query, never stored |
| Previous statuses and pending event sources | Coordinator memory | Lost on restart and on entry reload |
| Tag identity | Home Assistant tag registry | The chore stores the tag UUID, which survives a rename of the `tag.*` entity |
| Card file registration | Lovelace resources | Updated in place when the cache-busting query changes |

## Key flows

### Completing a chore from an action

The sequence shows what happens between a `complete_item` call and the events and entity updates it causes. A todo checkbox and a tag scan call the same helper with a different event source.

```mermaid
sequenceDiagram
    participant Caller
    participant Action as complete_item handler
    participant Helper as Shared helper (actions.py)
    participant Chore as Chore model
    participant Store
    participant Coord as Coordinator
    participant Entities
    participant Bus as Event bus
    Caller->>Action: complete_item
    Action->>Helper: async_complete_chore
    Helper->>Chore: apply_completion
    Helper->>Coord: mark_source (complete)
    Helper->>Store: save chore
    Helper->>Coord: refresh
    Coord->>Chore: compute status
    Coord->>Bus: status_changed, only if the status changed
    Coord->>Entities: coordinator update
```

The source is consumed by one refresh. [Chore lifecycle](chore-lifecycle.md#event-sources) explains why.

### Chore status

The state diagram shows how time and completions move a chore between statuses. `pending_at` is the anchor minus the pending period, `overdue_at` is the anchor plus the grace period, and the anchor is the due time for the current occurrence. Completed chores stay `completed` until the next pending window opens. [Chore lifecycle](chore-lifecycle.md) has the anchor rules per type.

```mermaid
stateDiagram-v2
    [*] --> pending: created (scheduled, interval, or future oneshot)
    [*] --> due: oneshot created past its due time
    [*] --> overdue: oneshot created past overdue_at
    [*] --> completed: created with a tag scanned earlier
    completed --> pending: now reaches pending_at
    completed --> due: now reaches the anchor (pending period of zero)
    pending --> due: now reaches the anchor
    due --> overdue: now reaches overdue_at
    pending --> completed: completion
    due --> completed: completion
    overdue --> completed: completion
```

Three writes replace the anchor or the completion, and the status is recomputed from the result, so they can produce any status:

- **Skip**: usually `completed`, dormant until the new pending window. A oneshot's default skip clears its due date, so it reads `pending`.
- **Uncomplete**: restores the previous completion, and reopens a terminal chore.
- **Reschedule**: an `update_item` schedule change or a todo due edit, which also reopens a terminal chore.

A terminal chore (a finished oneshot, or a series that has reached its `until` or `count`) reads `completed` until an uncomplete or a reschedule reopens it.

### Tag scan

The flowchart shows when a scanned tag completes a chore. Each chore that shares the tag is evaluated on its own. The one-minute debounce drops a repeat read of the same tap, which would otherwise reset an interval chore, add a completion, and overwrite the undo slot.

```mermaid
flowchart TD
    scan["tag_scanned with tag_id"] --> match{"Chore trigger_tag_id equals tag_id?"}
    match -->|no| ignore["Ignore"]
    match -->|yes| term{"Chore terminal?"}
    term -->|yes| ignore
    term -->|no| debounce{"Within 1 minute of last_completed?"}
    debounce -->|yes| ignore
    debounce -->|no| kind{"Interval chore?"}
    kind -->|yes| done["Complete with source tag"]
    kind -->|no| status{"Status is completed?"}
    status -->|yes| ignore
    status -->|no| done
```

On creation, `create_item` seeds `last_completed` from the tag's last-scanned time, so a migration from an existing tag system keeps the latest completion. The chore then usually starts as `completed` and not `pending`.

### Card refresh

The card calls `get_items` once per configured list over the WebSocket API and merges the results in the browser. It refetches every `update_interval` seconds (default 60) and when a `state_changed` event arrives for one of its configured calendar entities. Home Assistant fires that event only when the calendar's state or attributes change: its `on` or `off` state, or its nearest due event. A change that alters neither, such as completing a chore that is not the next one due while others are still due, appears at the next poll. Item rows, dialogs, and filters are in [Lovelace card](card.md).

## Interfaces

Everything outside calls the integration through Home Assistant, which treats every caller alike: automations, scripts, the card, and users in Developer tools.

| Action | Purpose |
|---|---|
| `create_item` | Create a chore in a list |
| `update_item` | Change fields, reschedule, or convert to another chore type |
| `delete_item` | Delete a chore |
| `complete_item` | Record a completion |
| `uncomplete_item` | Undo the last completion |
| `skip_item` | Move the current occurrence |
| `hide_completed_items` | Set the completed-items cutoff and delete finished chores that are not persisted |
| `get_items` | Return a list's chores and its cutoff (response only) |

| Event | Fires when |
|---|---|
| `chore_calendar_item_created` | A chore is persisted, by `create_item` or `todo.add_item` |
| `chore_calendar_item_deleted` | A chore is deleted, by `delete_item` or the completed-items sweep |
| `chore_calendar_status_changed` | A chore's status differs from the previous evaluation. The `source` field says why. `entity_id` is null when the list's calendar entity is not registered |

| Entity | Per | Purpose |
|---|---|---|
| Calendar (`{entry_id}`) | List | Shows due and completion markers, and is `on` while any chore is `due` or `overdue` |
| Todo (`{entry_id}_todo`) | List | Lists chores for the native todo card, and accepts create and update |
| Sensor (`{entry_id}_{uid}`) | Chore | State is the chore status. Attributes are in the automations reference |

The card file is served at `/chore_calendar/chore-calendar-card.js`.

## Feature details

- [Chore lifecycle](chore-lifecycle.md): the anchor and window rules for each chore type, completion, undo, streak, skip, and type conversion.
- [Calendar, todo, and hide completed](platforms.md): how each platform derives its items and which todo features are on.
- [Storage](storage.md): the stored schema, field meanings, and migrations.
- [Lovelace card](card.md): timeline, rows, dialogs, filters, and `card_mod` parts.

## Failure behavior

The integration makes no network calls (`iot_class` is `calculated`), so its failures come from Home Assistant, the browser, and its own storage.

| Case | What stops | What continues | What you see |
|---|---|---|---|
| Home Assistant restarts | The first evaluation fires no status events, because there are no previous statuses | Chores load from the store, and status is recomputed from timestamps | Correct statuses. A transition that happened during downtime fires no event |
| Store file is missing | Nothing | The list starts empty | An empty list |
| A stored chore fails to load | Setup of that list, because loading raises on the first bad item | Other lists | The entry shows a setup error. This is deliberate: skipping the item would let the next save delete it |
| The linked tag is deleted | Scans of that tag | The chore works by other means | `trigger_entity` is null on the sensor |
| Lovelace resources are YAML-managed or not loaded | Resource registration | The card loads through `add_extra_js_url` | The card works, with the race the resource path avoids |
| The card file is missing from `www/` | Card registration | Entities, actions, and events | No card |
| Home Assistant lacks calendar listener invalidation (see [Open questions](#open-questions)) | Dashboard refresh | Everything else | The calendar panel shows stale events until you navigate or reload |
| A card fetch fails for one list | That refresh for every list on the card, because the card fetches all lists together | The next poll | The previous items stay, or "no chores" shows on first load. The error goes to the browser console |
| Card cannot subscribe to events | Instant refresh | Polling | The card updates at the next poll |

## Security

The store holds person entity IDs (assignees and who completed a chore) and completion history. Diagnostics redact the person entity IDs and keep chore names, descriptions, and timestamps. The actions check no permissions beyond Home Assistant's own, so any Home Assistant user can change any list. This is intended, because the integration treats household members as equally trusted.

## Decisions

| Decision | Reason | Rejected |
|---|---|---|
| Changes go through actions and the todo entity | This matches the native `calendar` and `todo` entities | Button entities and an options flow for chore changes |
| The calendar generates events and stores none | The chore data is the single source, so events cannot drift from it | Stored calendar events |
| Every calendar event is a zero-duration marker, and the calendar overrides `state` | A long grace period would draw a multi-day block, and the default `state` can never be `on` for a zero-duration event | Spanning events, and the default `state` |
| `todo.add_item` creates a oneshot and the todo entity cannot delete | A one-off is the only type with one-to-one todo semantics, and a delete is ambiguous between one occurrence and the series | Configuring recurrence from the add dialog, and advertising delete |
| Hiding completed chores uses a per-list cutoff | A recurring chore needs `last_completed` to compute its status, so completions cannot be deleted | A true delete of completed items |
| Skip applies to one chore at a time | The integration tracks chores and does not edit calendars | Per-occurrence skip by `recurrence_id`, and a list-level skip (deferred) |
| An interval `count` counts completions | An interval occurrence exists only once completed | RFC 5545 `COUNT`, which counts grid occurrences |
| Type conversion copies an allowlist of fields | A field added later is dropped by default, so it cannot leak onto an incompatible type | Deleting known fields from a copy |

## Open questions

- Does Home Assistant 2026.11, the minimum version, always provide `CalendarEntity.async_update_event_listeners`? If it does, the missing-invalidation row in Failure behavior and its fallback in `coordinator.py` can go.
