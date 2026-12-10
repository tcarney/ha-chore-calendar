"""Abstract chore base class and shared serialization helpers."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from custom_components.chore_calendar.const import (
    DEFAULT_GRACE_PERIOD_MINS,
    DEFAULT_PENDING_PERIOD_MINS,
    PERIOD_WALK_LIMIT,
    ChoreStatus,
    ChoreType,
)
from homeassistant.util import dt as dt_util


@dataclass
class BaseChore(abc.ABC):
    """Abstract base for all chore types."""

    uid: str
    chore_name: str
    chore_type: ChoreType
    # Optional free-text detail, propagated to CalendarEvent.description on
    # emitted due events. Deliberately no `location` counterpart — that is a
    # calendar-only concept with no parallel in the todo domain.
    description: str | None = None
    trigger_tag_id: str | None = None
    assigned_to: list[str] = field(default_factory=list)
    created_at: datetime | None = None
    last_completed: datetime | None = None
    last_completed_by: str | None = None
    # Internal undo slot — holds the prior completion so it can be restored
    # once via uncomplete_item. Not user-facing.
    previous_last_completed: datetime | None = None
    previous_last_completed_by: str | None = None
    # Explicit due override for the current occurrence. When set it *is* the
    # operative due — whether it defers past the natural anchor or advances
    # ahead of it ("do it tomorrow instead of Monday"). Cleared by the next
    # completion (see ``apply_completion``) or explicitly (todo due-date
    # cleared), after which the natural cadence resumes.
    skipped_until: datetime | None = None
    previous_skipped_until: datetime | None = None
    # When True, the current occurrence is satisfied terminally — compute_status
    # short-circuits to COMPLETED and compute_due_range/compute_next_due return
    # None. Set by `apply_completion` via the `_completion_is_terminal` hook for
    # types whose completion does not roll forward (every OneshotChore
    # completion; an UNTIL/COUNT-exhausted ScheduledChore or IntervalChore).
    # Cleared by `revert_completion` and by reschedule paths that re-enter the
    # cycle.
    terminal: bool = False
    # When False (default), a terminal-completed chore is deleted on the next
    # hide_completed_items / todo.remove_completed_items sweep; when True it
    # stays in storage, re-enterable via update_item. Cross-type lifecycle
    # alongside `terminal` (the OneshotChore pattern, extended to UNTIL/COUNT
    # recurring chores). Serialized within each type's `schedule` sub-dict.
    persist: bool = False
    # Lifetime completion counter — incremented by `apply_completion` and
    # decremented by `revert_completion` so the undo path stays symmetric.
    # Not backfillable for chores predating the field; counts forward from
    # zero. Drives the interval-chore `count` lifecycle (an interval occurrence
    # exists only once completed, so completions are its occurrences).
    completion_count: int = 0
    # Consecutive on-time completions. Only ``ScheduledChore`` changes it (see
    # ``_streak_after_completion``); surfaces read ``current_streak``, which
    # reports 0 while the chore is overdue.
    streak: int = 0
    # Undo slot for ``streak``, saved by ``apply_completion`` and restored by
    # ``revert_completion``.
    previous_streak: int = 0
    # Window before the operative due time during which a chore reads as
    # PENDING (upcoming, completable early). Shared by all chore types.
    pending_period: timedelta = field(default_factory=lambda: timedelta(minutes=DEFAULT_PENDING_PERIOD_MINS))
    # Window after the operative due time during which a chore stays DUE
    # before flipping to OVERDUE. Shared by all chore types.
    grace_period: timedelta = field(default_factory=lambda: timedelta(minutes=DEFAULT_GRACE_PERIOD_MINS))

    @abc.abstractmethod
    def _anchor_due_at(self, now: datetime) -> datetime | None:
        """Return the type-specific due anchor (without skip handling).

        Returns None when the chore is unscheduled — interval with no prior
        completion, oneshot with no ``due_datetime``. Skip handling is
        layered on by ``_operative_due_at``, which wraps this method.

        Initial-state convention (compare across types — see docs/architecture.md):

        - ``ScheduledChore``: pins to the first active-day ``period_due``
          at or after ``created_at`` for never-completed chores; walks
          back from the candidate period for completed chores. Always
          non-None.
        - ``IntervalChore``: ``last_completed + interval`` once first
          completion lands; None until then.
        - ``OneshotChore``: returns ``due_datetime`` directly, which may
          be None for unscheduled chores.
        """

    def _operative_due_at(self, now: datetime) -> datetime | None:
        """Return the operative due time, honoring a due override.

        ``skipped_until``, when set, replaces the type-specific anchor
        outright — in both directions. A later value defers the current
        occurrence; an earlier value advances it. The override holds through
        OVERDUE (so "overdue by" reads from the override, not a stale natural
        anchor) and is released only by a completion or an explicit clear,
        at which point the natural cadence resumes. The natural anchor cannot
        organically overtake an override: scheduled pins to the oldest
        uncompleted period, and interval/oneshot anchors are fixed until
        completion.
        """
        if self.skipped_until is not None:
            return self.skipped_until
        return self._anchor_due_at(now)

    def compute_status(self, now: datetime) -> ChoreStatus:
        """Compute the current chore status from the operative anchor.

        Unified state machine across types. The operative anchor (set by
        ``_operative_due_at``) determines ``due_at``; from there the same
        window math applies: ``pending_at = due_at - pending_period`` and
        ``overdue_at = due_at + grace_period``.

        Terminal short-circuit: a chore flagged ``terminal=True`` reports
        COMPLETED unconditionally. This is the explicit "current occurrence
        is satisfied and won't roll forward" state set by ``apply_completion``
        on types without a next cycle. Reschedule paths (e.g. oneshot
        ``update_item`` setting a new ``due_datetime``) clear the flag.

        Initial-state convention: a chore with no operative anchor — interval
        without a prior completion, oneshot without a ``due_datetime`` —
        reports PENDING (unscheduled but actionable). When ``now`` falls
        before ``pending_at`` and no completion has landed in the current
        cycle, the fallthrough rule reads:

        - ``last_completed`` is set → COMPLETED (the previous cycle was
          satisfied; the chore is dormant until ``pending_at``).
        - ``last_completed`` is None → PENDING (the chore is awaiting its
          first action — keep it visible in the upcoming list).

        See ``_anchor_due_at`` for the per-type rules that produce the
        anchor in the first place.
        """
        if self.terminal:
            return ChoreStatus.COMPLETED
        due_at = self._operative_due_at(now)
        if due_at is None:
            return ChoreStatus.PENDING

        pending_at = due_at - self.pending_period
        overdue_at = due_at + self.grace_period

        # A due override may place ``now`` well before its pending window —
        # treat the gap before pending_at as COMPLETED (the occurrence is
        # explicitly rescheduled; dormant until its window opens).
        if self.skipped_until is not None and now < pending_at:
            return ChoreStatus.COMPLETED

        # Completion landing within the current cycle's pending window
        # marks the cycle satisfied.
        if self.last_completed is not None and self.last_completed >= pending_at:
            return ChoreStatus.COMPLETED

        if now >= overdue_at:
            return ChoreStatus.OVERDUE
        if now >= due_at:
            return ChoreStatus.DUE
        if now >= pending_at:
            return ChoreStatus.PENDING

        # Fallthrough — ``now`` is before ``pending_at``. A previous
        # completion implies the cycle is satisfied (dormant); no completion
        # implies the chore is awaiting first action.
        if self.last_completed is not None:
            return ChoreStatus.COMPLETED
        return ChoreStatus.PENDING

    def compute_due_range(self, now: datetime) -> tuple[datetime, datetime] | None:
        """Return (due_at, overdue_at) for the current cycle, or None.

        Returns None when the chore is terminal-completed (no further window
        to surface) or has no operative anchor.
        """
        if self.terminal:
            return None
        due_at = self._operative_due_at(now)
        if due_at is None:
            return None
        return (due_at, due_at + self.grace_period)

    def compute_next_due(self, now: datetime) -> datetime | None:
        """Return the next due datetime, or None when not applicable.

        Default implementation: a terminal chore has no next due; otherwise
        the skip-aware operative anchor *is* the next due. This is exactly
        right for ``IntervalChore`` and ``OneshotChore``, whose next due is
        their operative anchor. ``ScheduledChore`` overrides this — its grid
        next-due pins to the overdue period and otherwise rolls to the
        following occurrence, semantics the operative anchor doesn't capture.
        """
        if self.terminal:
            return None
        return self._operative_due_at(now)

    def _occurrence_after(self, due_at: datetime) -> datetime | None:
        """Return the occurrence that follows *due_at* on this chore's grid.

        Drives the missed-occurrence walk. The default returns None: an
        interval chore's cycle restarts from its completion and a oneshot
        has no successor, so neither has a grid to walk. ``ScheduledChore``
        steps the rrule.
        """
        return None

    def compute_missed_occurrences(self, now: datetime) -> list[datetime]:
        """Return the due times of every uncompleted period whose grace period has lapsed.

        Ascending, starting at the operative anchor (``skipped_until`` when a
        skip is active, so periods deferred by the skip count as skipped
        rather than missed) and stepping ``_occurrence_after`` while
        ``due + grace_period <= now``. Every period after the anchor is
        uncompleted by construction: the anchor is the oldest unsatisfied
        period. Empty unless the chore is OVERDUE, so ``bool(result)`` is
        equivalent to that status. Bounded by ``PERIOD_WALK_LIMIT``.
        """
        if self.compute_status(now) is not ChoreStatus.OVERDUE:
            return []
        due_at = self._operative_due_at(now)
        if due_at is None:
            return []
        missed = [due_at]
        for _ in range(PERIOD_WALK_LIMIT - 1):
            following = self._occurrence_after(due_at)
            if following is None or following + self.grace_period > now:
                break
            missed.append(following)
            due_at = following
        return missed

    def compute_upcoming_due(self, now: datetime) -> datetime | None:
        """Return the first uncompleted occurrence that is not yet missed, or None.

        Only a grid-anchored chore has one. The default (interval, oneshot)
        returns None. ``ScheduledChore`` overrides this.
        """
        return None

    @abc.abstractmethod
    def apply_default_skip(self, now: datetime) -> datetime | None:
        """Apply type-specific default-skip behavior; return the operative anchor.

        Most types defer the next occurrence by setting ``skipped_until``; the
        returned value mirrors that. Some types (e.g. ``OneshotChore``) clear
        a different anchor instead and return ``None`` to signal "no operative
        anchor". Used by the skip handler for logging only — the resulting
        status transition surfaces via ``chore_calendar_status_changed`` with
        ``source=skip``.
        """

    def apply_completion(self, timestamp: datetime, completed_by: str | None) -> None:
        """Record a completion, saving the prior state to the undo slot.

        After the completion is recorded, ``_completion_is_terminal`` decides
        whether it ends the chore's series (every oneshot completion; an
        ``until`` / ``count``-exhausted recurring completion). It runs before
        the skip decision so ``_skip_outlives_completion`` sees the final
        ``terminal`` flag, and after the counters so it sees the updated
        ``completion_count`` and ``last_completed``.

        An active ``skipped_until`` survives only when it is later than the
        natural next due this completion produces (see
        ``_skip_outlives_completion``); otherwise it is cleared so the natural
        cadence resumes. Either way the pre-completion value is saved to the
        undo slot, so ``revert_completion`` restores the same skip state.
        """
        # Judge the streak first: it reads the status before this completion lands.
        new_streak = self._streak_after_completion(timestamp)
        self.previous_streak = self.streak
        self.streak = new_streak
        self.previous_last_completed = self.last_completed
        self.previous_last_completed_by = self.last_completed_by
        self.last_completed = timestamp
        self.last_completed_by = completed_by
        self.completion_count += 1
        if self._completion_is_terminal(timestamp):
            self.terminal = True
        self.previous_skipped_until = self.skipped_until
        if self.skipped_until is not None and not self._skip_outlives_completion(timestamp):
            self.skipped_until = None

    def _skip_outlives_completion(self, timestamp: datetime) -> bool:
        """Return True when the active skip is later than the natural next due.

        A skip is a floor on the next occurrence. A completion that lands
        before the skipped occurrence's window (a scheduled chore completed
        early, or an interval chore whose reset clock still comes due before
        ``skipped_until``) is recorded as history but does not lift that
        floor, so the deferral holds. A completion that satisfies the skipped
        occurrence, or that pushes the natural next due past it, makes the
        skip redundant and it is cleared. A terminal completion has no next
        due, so the skip never survives it. Requires ``skipped_until`` to be
        set; the natural next due is evaluated with the override lifted.
        """
        if self.terminal:
            return False
        skipped_until = self.skipped_until
        self.skipped_until = None
        try:
            natural_next = self.compute_next_due(timestamp)
        finally:
            self.skipped_until = skipped_until
        return natural_next is not None and skipped_until is not None and skipped_until > natural_next

    def _completion_is_terminal(self, timestamp: datetime) -> bool:
        """Return True when the just-recorded completion ends the series.

        Default False — a recurring chore rolls forward to its next cycle.
        ``OneshotChore`` overrides to True (every completion is terminal);
        ``ScheduledChore`` / ``IntervalChore`` override to test their
        ``until`` / ``count`` lifecycle. Called by ``apply_completion`` after
        the completion is recorded.
        """
        del timestamp
        return False

    def _streak_after_completion(self, timestamp: datetime) -> int:
        """Return the streak a completion at *timestamp* produces.

        Default: unchanged. Only ``ScheduledChore`` keeps a streak. Called by
        ``apply_completion`` before it records the completion, so the status
        it reads is the pre-completion status.
        """
        del timestamp
        return self.streak

    def settle_streak(self, now: datetime) -> None:
        """Store the read-time streak reset before an anchor move can hide it.

        Default: no-op. ``ScheduledChore`` stores 0 when the chore is overdue
        at *now*. Called by the skip, todo due-edit, and update paths.
        """
        del now

    def current_streak(self, now: datetime) -> int | None:
        """Return the streak to display at *now*, or None for types without one."""
        del now
        return None

    def revert_completion(self) -> None:
        """Restore the previous completion state from the undo slot.

        Also restores ``skipped_until`` if it was cleared by the completion,
        keeping skip state symmetric with the other previous-* fields, and
        clears ``terminal`` — reverting a completion always reopens the cycle,
        for every chore type. Raises ValueError if there is no completion to
        revert.
        """
        if self.last_completed is None:
            msg = "Chore has no completion to revert."
            raise ValueError(msg)
        self.last_completed = self.previous_last_completed
        self.last_completed_by = self.previous_last_completed_by
        self.skipped_until = self.previous_skipped_until
        self.previous_last_completed = None
        self.previous_last_completed_by = None
        self.previous_skipped_until = None
        self.terminal = False
        # ``previous_streak`` keeps its value, so a second revert leaves the
        # streak unchanged instead of reaching two completions back.
        self.streak = self.previous_streak
        # Floor at zero: chores stored before the counter existed load with
        # completion_count=0 even when last_completed is set, so a revert of
        # such a completion must not go negative.
        self.completion_count = max(0, self.completion_count - 1)

    @abc.abstractmethod
    def _schedule_to_dict(self) -> dict[str, Any]:
        """Serialize type-specific schedule fields."""

    def schedule_description(self) -> dict[str, Any]:
        """Return a human-friendly schedule dict for sensor attributes.

        Combines per-type ``_schedule_to_dict`` output with the cross-type
        ``pending_period_mins`` / ``grace_period_mins`` window fields so the
        sensor's ``schedule`` attribute presents a single unified view.
        Subclasses extend ``_schedule_to_dict`` for type-specific shape;
        the windows are added here uniformly.
        """
        data = self._schedule_to_dict()
        data["pending_period_mins"] = int(self.pending_period.total_seconds() // 60)
        data["grace_period_mins"] = int(self.grace_period.total_seconds() // 60)
        return data

    def to_dict(self) -> dict[str, Any]:
        """Serialize the chore to a storage-compatible dict."""
        return {
            "uid": self.uid,
            "chore_name": self.chore_name,
            "chore_type": str(self.chore_type),
            "description": self.description,
            "schedule": self._schedule_to_dict(),
            "pending_period_mins": int(self.pending_period.total_seconds() // 60),
            "grace_period_mins": int(self.grace_period.total_seconds() // 60),
            "terminal": self.terminal,
            "completion_count": self.completion_count,
            "streak": self.streak,
            "previous_streak": self.previous_streak,
            "trigger_tag_id": self.trigger_tag_id,
            "assigned_to": list(self.assigned_to),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_completed": self.last_completed.isoformat() if self.last_completed else None,
            "last_completed_by": self.last_completed_by,
            "previous_last_completed": (
                self.previous_last_completed.isoformat() if self.previous_last_completed else None
            ),
            "previous_last_completed_by": self.previous_last_completed_by,
            "skipped_until": self.skipped_until.isoformat() if self.skipped_until else None,
            "previous_skipped_until": (
                self.previous_skipped_until.isoformat() if self.previous_skipped_until else None
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BaseChore:
        """Deserialize a chore from a storage dict, dispatching on chore_type.

        Subclasses are imported lazily so the sibling modules can import
        ``BaseChore`` without forming a cycle.
        """
        # Local import: each subclass module imports from .base, so importing
        # them at module scope here would form a cycle.
        from .interval import IntervalChore  # noqa: PLC0415 - cycle break
        from .oneshot import OneshotChore  # noqa: PLC0415 - cycle break
        from .scheduled import ScheduledChore  # noqa: PLC0415 - cycle break

        chore_type = ChoreType(data["chore_type"])
        base_kwargs = _extract_base_kwargs(data, chore_type)

        if chore_type == ChoreType.SCHEDULED:
            return ScheduledChore.from_schedule(base_kwargs, data["schedule"])
        if chore_type == ChoreType.INTERVAL:
            return IntervalChore.from_schedule(base_kwargs, data["schedule"])
        if chore_type == ChoreType.ONESHOT:
            chore: OneshotChore = OneshotChore.from_schedule(base_kwargs, data["schedule"])
            # Backfill `terminal` for legacy stores written before the flag
            # existed: a oneshot was terminal-completed iff its completion
            # landed inside the current cycle's pending window.
            if "terminal" not in data and chore.due_datetime is not None and chore.last_completed is not None:
                pending_at = chore.due_datetime - chore.pending_period
                chore.terminal = chore.last_completed >= pending_at
            return chore

        msg = f"Unknown chore_type: {chore_type}"
        raise ValueError(msg)


def _parse_local(raw: Any) -> datetime | None:
    """Parse a stored ISO timestamp, coercing a naive value to local tz.

    Every timestamp on ``BaseChore`` is compared against a tz-aware ``now``,
    so all of them must load tz-aware. Stores written before ``complete_item``
    coerced its ``completed_at`` argument can hold a naive ``last_completed``;
    loading that as-is makes ``compute_status`` raise on the comparison. The
    per-type floating-local fields (``dtstart``, ``until``) live in the
    ``schedule`` sub-dict and are deliberately not routed through here.
    """
    if not raw:
        return None
    parsed = dt_util.parse_datetime(raw)
    if parsed is not None and parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def _extract_base_kwargs(data: dict[str, Any], chore_type: ChoreType) -> dict[str, Any]:
    """Extract shared BaseChore fields from a storage dict."""
    return {
        "uid": data["uid"],
        "chore_name": data["chore_name"],
        "chore_type": chore_type,
        "description": data.get("description"),
        "trigger_tag_id": data.get("trigger_tag_id"),
        "assigned_to": list(data.get("assigned_to", [])),
        "created_at": _parse_local(data.get("created_at")),
        "last_completed": _parse_local(data.get("last_completed")),
        "last_completed_by": data.get("last_completed_by"),
        "previous_last_completed": _parse_local(data.get("previous_last_completed")),
        "previous_last_completed_by": data.get("previous_last_completed_by"),
        "skipped_until": _parse_local(data.get("skipped_until")),
        "previous_skipped_until": _parse_local(data.get("previous_skipped_until")),
        "terminal": bool(data.get("terminal", False)),
        "completion_count": int(data.get("completion_count", 0)),
        "streak": int(data.get("streak", 0)),
        "previous_streak": int(data.get("previous_streak", 0)),
        "pending_period": timedelta(minutes=data.get("pending_period_mins", DEFAULT_PENDING_PERIOD_MINS)),
        "grace_period": timedelta(minutes=data.get("grace_period_mins", DEFAULT_GRACE_PERIOD_MINS)),
    }
