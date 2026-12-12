# Lovelace card

How the `chore-calendar-card` custom card gets its data and renders it. Read this before changing anything in `card/`. The card lives in this repository under `card/`, so the card and the integration version together. Configuration options, action types, and dialog use are in the README's [Use the card](../README.md#use-the-card) section. The refresh flow is in the [architecture overview](architecture.md#card-refresh).

The card is a Lit component built with Rollup. `script/card/build` bundles it and copies the result to `custom_components/chore_calendar/www/`, and the integration serves that file.

## Data source

The card calls `chore_calendar.get_items` once for each configured entity, through the WebSocket `call_service` message with `return_response`. It merges the results in the browser. A list's `exclude` statuses and its `completed_cleared_at` cutoff apply at fetch time and always stay in effect. The period filters, `hide_completed`, and the "Show all" toggle apply afterward on the merged data, and "Show all" lifts the period filters and `hide_completed` only.

Fields per item, as the card types them:

```typescript
interface ChoreItem {
  uid: string;
  chore_name: string;
  description: string | null;
  chore_type: 'scheduled' | 'interval' | 'oneshot';
  status: 'completed' | 'pending' | 'due' | 'overdue';
  next_due: string | null;       // ISO 8601
  upcoming_due: string | null;   // ISO 8601; scheduled only
  missed_count: number;
  missed_occurrences: string[];  // ISO 8601, ten most recent, ascending
  last_completed: string | null; // ISO 8601
  last_completed_by: string | null;
  assigned_to: string[];
  trigger_entity: string | null;
  schedule: string | Record<string, unknown>;  // Type-specific dict; see Storage
  selector?: ChoreSelector;      // Structured recurrence fields for display and editing
}
```

The response also carries `completed_cleared_at: string | null` at the top level. `get_items` returns `streak` for each item too, and the card does not read it. The `selector` field is the inverse of the `create_item` and `update_item` selector, so the edit dialog fills in without parsing an RRULE in the browser.

## Timeline

The timeline merges chores from all configured lists and sorts them by status group, then by time inside the group. Empty sections are hidden.

| Section | Contains | Sort |
|---|---|---|
| Overdue | `overdue` chores | `next_due` ascending (most overdue first) |
| Due | `due` chores | `next_due` ascending |
| Upcoming | `pending` chores | `next_due` ascending (soonest first) |
| Completed | `completed` chores | `last_completed` descending (most recent first) |

A pending chore with no `next_due` (unscheduled) is hidden when `due_date_period` is set, matching the native `todo-list-card`. The filter means "items due within this window", and undated items are in no window.

The header has an add button that opens the create dialog (hidden by `hide_add_button`). The footer has a "Show all" toggle (hidden by `hide_show_all`) that appears only when filters hide something.

## Row anatomy

Each row, left to right:

- **Left color bar**: a 5 px border in the list's color. The card assigns each list a color from the default palette when `color` is omitted, so the bar renders for a single list too.
- **Status indicator**: a Unicode glyph per status (`✗` overdue, `●` due, `○` pending, `✓` completed), in the row's text color. The card imports no icon library.
- **Chore name**: primary text, one line, with an ellipsis on overflow.
- **Assignee badges**: one small avatar per assignee, using the person's `entity_picture` and falling back to their icon. The name shows as a tooltip.
- **Time text**: secondary text, right-aligned, in the error color for an overdue chore.
  - Overdue: "Overdue by {duration}", measured from `next_due` plus the grace period
  - Due: "Due"
  - Pending: "in {duration}"
  - Completed: nothing, because the row carries the check glyph

Completed rows have 0.6 opacity.

### Default color palette

When `color` is omitted, a list takes the palette color at its position in `entities`, cycling after the last: blue, red, amber, green, orange, cyan, purple, and pink. A list with an explicit color still uses up its position. A theme name such as `"red"` maps to `var(--red-color)` and follows light and dark themes. Raw CSS values (hex codes, `rgb()`) are also accepted.

## Detail dialog

The dialog leads with the current status and keeps descriptive metadata muted beneath it, so an overdue chore with missed periods reads as one status block. It has these parts:

- **Header**: the chore name only, matching other Home Assistant dialogs. The body's side padding is 20 px so the row icons line up with the header's close button.
- **Status block**: the status glyph and the row's time text ("Overdue by 2 days", "Due", "Due in 3 days"), in the status color. A completed chore shows "Done {time}" followed by the completer's avatar. Context lines follow in secondary text, in chronological order:
  - "Last done: {time}" with the completer's avatar, omitted while `completed`
  - "{missed_count} missed: {dates}" when `missed_count` is above 1, with a leading ellipsis when the count exceeds the listed dates. A single missed period is omitted, because the "Overdue by" headline already measures it more precisely
  - `upcoming_due` labeled by its own window state: "Upcoming" before `pending_at`, "Pending" inside the pending window, "Due" after the due time (computed in the browser from `pending_period_mins`)
- **Metadata rows**: an MDI icon and a value in secondary color, with no labels, shown only when the item has data for that row. A row can carry context lines in the same style, indented to the text column.

| Row | Icon | Shows |
|---|---|---|
| List | `<ha-state-icon>` of the calendar entity | The calendar entity's friendly name, always first |
| Schedule | `mdi:calendar-clock` | The schedule description, then the assignee avatars (the same `<chore-assignees>` element the row uses), and a "Tag: {name}" context line when a trigger tag is set |
| Description | none | The free-text description, in primary color |

Completion times read "Today 8:15 AM", "Yesterday 7:14 PM", a weekday within the last week, or a short date ("Mar 28").

The footer has an "Edit" button (hidden by `hide_edit_button`). A chore that is not completed also gets "Skip" (left) and "Complete" (right). A completed chore gets "Uncomplete" when `allow_uncomplete` is on and the chore has a `last_completed`. A tap on "Skip" or "Complete" calls the action. Holding either one opens a second dialog for the action's optional fields (the skip target, or the completion time and person).

## Theming

- Colors come from Home Assistant CSS custom properties, so dark and light themes work without extra rules.
- Elements carry stable `part` attributes, so `card_mod` users can target them with `::part()`.
- The detail dialog exposes these parts (`chore-detail-dialog::part(...)`): `title`, `list`, `assignees`, `content`, `status` (plus `status-{status}`), `status-text`, `missed`, `upcoming`, `meta`, `schedule`, `trigger`, `last-completed`, `completed-by`, `description`, and `footer`.
