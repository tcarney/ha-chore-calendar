# <img src="custom_components/chore_calendar/brand/icon.png" alt="" height="42" valign="top"> Chore Calendar

Recurring household chores for Home Assistant, with a dashboard card

Chore Calendar tracks chores such as "take out the trash every Tuesday" or "change the water filter 90 days after the last change", and shows which ones are due, overdue, or done. You create and complete chores from the included dashboard card. Each chore list also appears as a calendar, a todo list, and one sensor per chore, for automations. All data stays in your Home Assistant instance; there is no device or cloud service.

![A standard Home Assistant calendar card and the included Chore Calendar card side by side, showing the same chores in both views.](docs/images/dashboard.png)

## Features

- **Dashboard card**: create, edit, complete, and skip chores from one timeline grouped by status. See [Use the card](#use-the-card).
- **Flexible schedules**: calendar repeats (every Tuesday, last Friday of the month), intervals since the last completion, and one-time tasks. See [How chores work](#how-chores-work).
- **NFC tags**: scan a tag to complete a chore. See [Complete chores with NFC tags](#complete-chores-with-nfc-tags).
- **Native todo and calendar**: each list works with Home Assistant's todo-list card, calendar card, and Assist.
- **Automations**: actions, per-chore sensors, and events. See the [automations reference](docs/automations.md).

<!-- ha-marketplace:exclude-start -->
## Installation

**Requires** Home Assistant 2026.11 or later. On Home Assistant 2026.4 to 2026.10, install version 0.14.0 through HACS.

[![Open your Home Assistant instance and open a repository inside the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=tcarney&repository=ha-chore-calendar&category=integration)

1. Select the button above, or go to **Settings** > **Marketplace** and search for **Chore Calendar**.
2. Select **Download**.
3. Restart Home Assistant.

<details>
<summary>Manual installation</summary>

1. Copy `custom_components/chore_calendar/` from the latest release into your Home Assistant `custom_components/` directory.
2. Restart Home Assistant.

</details>

<!-- ha-marketplace:exclude-end -->

## Quick start

1. Go to **Settings** > **Devices & services** > **Add integration**, search for **Chore Calendar**, and enter a name for the list, such as "Daily Chores". Each list you add gets its own calendar, todo list, and card entry.

   [![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=chore_calendar)

2. Edit a dashboard, add a card, and search for **Chore Calendar Card**. Select your list's calendar entity. The equivalent YAML:

   ```yaml
   type: custom:chore-calendar-card
   entities:
     - calendar.daily_chores
   ```

3. Select **+** in the card header to create your first chore.

## How chores work

Each chore has one of three types:

- **Scheduled**: repeats on fixed calendar dates, whether or not you did it last time. The trash goes out every Tuesday.
- **Interval**: comes due a set time after you last completed it. The water filter is changed 90 days after the last change.
- **Oneshot**: a one-time task, with or without a due date. File taxes by April 15.

A chore moves through four statuses, which are the card's sections:

| Status | Card section | Meaning |
| --- | --- | --- |
| `pending` | Upcoming | Coming up soon. You can complete it early. |
| `due` | Due | Due now. |
| `overdue` | Overdue | The grace period passed without a completion. |
| `completed` | Completed | Done for the current occurrence. |

Two settings on every chore control the timing. The pending period (default 3 hours) is how early the chore appears as upcoming. The grace period (default 1 hour) is how long after the due time it turns overdue. An overdue scheduled chore stays on its earliest missed date until you complete it, and one completion clears every missed date.

Completed oneshot chores stay in storage until you [clean them up](#clean-up-completed-chores).

## Use the card

<img src="docs/images/card.png" alt="The Chore Calendar card with Overdue, Due, Upcoming, and Completed sections." width="480">

Each row shows the chore's status, name, assignees, and due time. Tap a row to open its detail dialog.

### Create and edit chores

<img src="docs/images/card_edit.png" alt="The chore edit dialog, showing the edit options for a scheduled chore." width="480">

- **Create**: select **+** in the card header.
- **Edit**: select **Edit** in the detail dialog. Changing the **Type** of an existing chore converts it when you save, and clears its completion history.
- **Delete**: select **Delete** in the edit dialog, then confirm.

The form's repeat options match Home Assistant's calendar repeat editor. Two scheduled options, a season window (only certain months) and yearly day-of-month, are set through the [`update_item` action](docs/automations.md#chore_calendarupdate_item). The form keeps their values when you save.

### Complete, skip, and undo

<img src="docs/images/card_detail.png" alt="The chore detail dialog, showing the list, schedule, assignee, and Edit/Skip/Complete buttons." width="480">

The detail dialog shows the chore's status, last completion, missed dates, schedule, assignees, tag, and description. Its buttons:

- **Complete**: records a completion now.
- **Skip**: defers the chore without recording a completion. A scheduled chore moves to its next occurrence, an interval chore moves one interval from now, and a oneshot loses its due date.
- **Uncomplete**: undoes the most recent completion. Shown on completed chores when `allow_uncomplete` is enabled.

Hold **Complete** or **Skip** for half a second to set options. **Complete** then asks for the completion time and who did it. **Skip** asks for the date to defer to, which can be earlier than the current due date to pull a chore forward.

### Card options

All options are available in the card's visual editor.

| Option | Default | Description |
| --- | --- | --- |
| `entities` | required | `chore_calendar` calendar entities to display. Each entry is an entity ID or an object with the `entities[]` keys below. |
| `entities[].entity` | required | The calendar entity ID (object form). |
| `entities[].color` | auto | Color of the list's left bar: a theme color name such as `red`, or a CSS value such as `"#4FC3F7"`. The bar shows when the card has two or more lists. |
| `entities[].exclude` | `[]` | Statuses to hide for this list: `overdue`, `due`, `pending`, or `completed`. |
| `title` | - | Card title. |
| `hide_completed` | `false` | Hide the Completed section. |
| `due_date_period` | - | Duration: hide upcoming chores due further out than this. Due and overdue chores always show. Upcoming chores with no due date are hidden when this is set. |
| `completed_period` | - | Duration: hide completed chores done longer ago than this. |
| `hide_section_headers` | `false` | Hide the section headings. |
| `hide_card_background` | `false` | Make the card background transparent. |
| `allow_uncomplete` | `false` | Show **Uncomplete** on completed chores in the detail dialog. |
| `hide_add_button` | `false` | Hide the **+** button. |
| `hide_edit_button` | `false` | Hide **Edit** in the detail dialog. |
| `hide_show_all` | `false` | Hide the **Show all** footer that reveals chores hidden by `due_date_period`, `completed_period`, and `hide_completed`. |
| `update_interval` | `60` | Seconds between data refreshes. |
| `tap_action` | `details` | Row tap action. |
| `hold_action` | `none` | Row hold action. |
| `double_tap_action` | `none` | Row double-tap action. |

Row actions are `details` (open the detail dialog), `edit` (open the edit dialog), `complete` (complete without a dialog), `more-info`, `navigate`, `url`, `call-service`, and `none`. For example, tap to complete and hold for details:

```yaml
type: custom:chore-calendar-card
entities:
  - entity: calendar.daily_chores
    color: "#4FC3F7"
  - entity: calendar.weekly_chores
    exclude:
      - completed
due_date_period:
  days: 7
tap_action:
  action: complete
hold_action:
  action: details
```

## Complete chores with NFC tags

Assign a Home Assistant tag to a chore in the edit dialog, and scanning the tag completes the chore:

- **Interval chores** complete on every scan, because the next due date counts from the last completion.
- **Scheduled and oneshot chores** complete only while upcoming, due, or overdue. A scan while the chore is completed does nothing.

A second scan within one minute is ignored as a repeat read. Several chores can share one tag, and each is checked on its own. When you assign a tag at creation, the tag's last scan becomes the chore's last completion, so you keep history from an existing tag automation.

## Use the native todo-list card

Each list also works with Home Assistant's [todo-list card](https://www.home-assistant.io/dashboards/todo-list/):

```yaml
type: todo-list
entity: todo.daily_chores
```

From the todo-list card you can:

- Complete and uncomplete chores.
- Rename a chore or edit its description.
- Change the due date of the current occurrence. For a recurring chore this acts as a skip to the new date; clearing the date again undoes the skip.
- Add an item, which creates a oneshot chore.

Change a chore's schedule, or delete it, from the Chore Calendar card.

## Clean up completed chores

Completed oneshots and finished series stay listed until you run the `chore_calendar.hide_completed_items` action. It hides completed items from the calendar and todo list, and deletes finished chores that are not set to persist. Recurring chores keep their history and reappear on schedule.

An automation that cleans up nightly, keeping the last day of completions visible (illustrative, not tested as written):

```yaml
automation:
  - alias: "Clean up completed chores"
    triggers:
      - trigger: time
        at: "03:00:00"
    actions:
      - action: chore_calendar.hide_completed_items
        data:
          entity_id: calendar.daily_chores
          keep_for:
            hours: 24
```

## Automations

Each list creates these entities, named after the list:

- `calendar.daily_chores`: every upcoming occurrence and recent completion. Its state is `on` while any chore is due or overdue.
- `todo.daily_chores`: the list's chores as todo items.
- `sensor.daily_chores_<chore>`: one per chore. The state is the chore's status, and attributes include `next_due`, `last_completed`, and `streak`.

The [automations reference](docs/automations.md) documents every action, chore option, sensor attribute, and event.

## Troubleshooting

To enable debug logging, go to **Settings** > **Devices & services** > **Chore Calendar** and select **Enable debug logging**. To keep it on across restarts, add this to `configuration.yaml` and restart:

```yaml
logger:
  default: info
  logs:
    custom_components.chore_calendar: debug
```

To report a bug, open the menu on the list's integration entry, select **Download diagnostics**, and attach the file to your [issue](https://github.com/tcarney/ha-chore-calendar/issues). The file lists each chore's data, with assignees and completers redacted.

## Removal

1. Go to **Settings** > **Devices & services** > **Chore Calendar** and delete each entry. This deletes the entry's chores.
2. Remove the Chore Calendar cards from your dashboards.
3. Uninstall **Chore Calendar** from **Settings** > **Marketplace**.
4. Restart Home Assistant.

<!-- ha-marketplace:exclude-start -->
## Development

Requires Docker Desktop and VS Code with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers). Clone the repository, open it in VS Code, and select **Reopen in Container**.

Project scripts and code style are in [CLAUDE.md](CLAUDE.md). Design and internals are in [docs/architecture.md](docs/architecture.md).

<!-- ha-marketplace:exclude-end -->

## Acknowledgements

- Inspired by [Chore Helper](https://github.com/VolantisDev/ha-chore-helper)
- For chores with gamification, see [ChoreOps](https://github.com/ccpk1/ChoreOps)
- Card styling based on [week-planner-card](https://github.com/FamousWolf/week-planner-card)

## License

MIT. See [LICENSE](LICENSE).
