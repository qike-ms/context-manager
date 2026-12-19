"""Offline-only tail selection for evaluation, not provider context assembly."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterator, List, Optional, Sequence

from ..compactor import (
    CompactorConfig,
    TailSelection,
    _is_tool_result,
    _resolve_tail_token_budget,
    _sum_token_estimates,
)
from ..store import Message


@dataclass
class _MessageUnit:
    start_index: int
    system_index: Optional[int] = None
    incomplete: bool = False
    pending: int = 0

    @property
    def selectable(self) -> bool:
        # A pair crossing a system instruction is retained by the pin override,
        # not an invitation to scan older turns or trigger count fallback.
        crosses_pin = self.system_index is not None and self.system_index != self.start_index
        return not (self.incomplete or self.pending or crosses_pin)


def select_candidate_head_tail(
    delta: Sequence[Message],
    config: CompactorConfig,
    *,
    window_size: Optional[int],
) -> TailSelection:
    """Propose a contiguous verbatim suffix without summarizing or writing rows."""
    messages = list(delta)
    budget = _resolve_tail_token_budget(config, window_size)
    units = _conversation_units(messages)
    strategy = "count" if budget is None else "token_budget"
    fallback_reason = stopped_reason = None
    start = len(messages)
    used = 0

    if budget is not None:
        for unit in reversed(units):
            if not unit.selectable:
                stopped_reason = "incomplete_tool_history"
                break
            tokens = _sum_token_estimates(messages[unit.start_index:start])
            if tokens is None:
                strategy = "count_fallback"
                fallback_reason = "missing_token_estimate"
                break
            if used + tokens > budget:
                stopped_reason = "token_budget_exhausted"
                break
            used += tokens
            start = unit.start_index

    if budget is None or fallback_reason:
        # Restart at the end: the count target is independent of the budget.
        start = len(messages)
        target = start - max(0, int(config.keep_verbatim_n))
        for unit in reversed(units):
            if start <= target:
                break
            if not unit.selectable:
                stopped_reason = "incomplete_tool_history"
                break
            start = unit.start_index

    # Pins override both limits and include any crossing tool exchanges.
    for index, unit in enumerate(units):
        if unit.start_index >= start:
            break
        if unit.system_index is not None:
            start = _pinned_start(messages, units, index)
            stopped_reason = "pinned_system_message"
            break

    tail = messages[start:]
    return TailSelection(
        head=messages[:start],
        tail=tail,
        strategy=strategy,
        token_budget=budget,
        tail_tokens=_sum_token_estimates(tail) if budget is not None else None,
        fallback_reason=fallback_reason,
        stopped_reason=stopped_reason,
    )


def _conversation_units(messages: Sequence[Message]) -> List[_MessageUnit]:
    """Merge whole turns crossed by matching calls and results in one pass.

    Each boundary is pushed and popped at most once. Pending counts follow
    merged turns so an unresolved call blocks only its unit and older history.
    """
    units: List[_MessageUnit] = []
    pending: dict[str, int] = {}
    for idx, msg in enumerate(messages):
        if msg.role == "system":
            units.append(_MessageUnit(idx, system_index=idx))
        elif idx == 0 or msg.role == "user" or messages[idx - 1].role == "system":
            units.append(_MessageUnit(idx))

        if _is_tool_result(msg):
            result_id = _tool_id(msg.tool_call_id)
            origin = pending.pop(result_id, None) if result_id else None
            if origin is None:
                units[-1].incomplete = True
            else:
                while units[-1].start_index > origin:
                    merged = units.pop()
                    units[-1].pending += merged.pending
                    units[-1].incomplete |= merged.incomplete
                    if units[-1].system_index is None:
                        units[-1].system_index = merged.system_index
                units[-1].pending -= 1

        if msg.role == "assistant" and msg.tool_calls is not None:
            for call_id in _tool_call_ids(msg.tool_calls):
                if not call_id or call_id in pending:
                    units[-1].incomplete = True
                else:
                    pending[call_id] = idx
                    units[-1].pending += 1
    return units


def _pinned_start(
    messages: Sequence[Message], units: Sequence[_MessageUnit], pin: int
) -> int:
    """Keep available counterparts even for duplicate or out-of-order rows.

    Normal pairs are already merged. A pin can force genuinely incomplete
    units into the suffix, where the usual forward matching isn't enough.
    As before, expand to the earliest counterpart for each missing ID.
    """
    if not pin or not any(unit.incomplete or unit.pending for unit in units[pin:]):
        return units[pin].start_index

    first_call: dict[str, int] = {}
    first_result: dict[str, int] = {}
    for idx in range(pin):
        prefix = messages[units[idx].start_index:units[idx + 1].start_index]
        calls, results = _tool_history_ids(prefix)
        for key in calls:
            first_call.setdefault(key, idx)
        for key in results:
            first_result.setdefault(key, idx)

    # Only newly included rows can introduce new missing counterparts.
    seen_calls: set[str] = set()
    seen_results: set[str] = set()
    end = len(messages)
    while True:
        start = units[pin].start_index
        calls, results = _tool_history_ids(messages[start:end])
        seen_calls.update(calls)
        seen_results.update(results)
        previous = pin
        for key in results - seen_calls:
            pin = min(pin, first_call.get(key, pin))
        for key in calls - seen_results:
            pin = min(pin, first_result.get(key, pin))
        if pin == previous:
            return start
        end = start


def _tool_history_ids(messages: Sequence[Message]) -> tuple[set[str], set[str]]:
    calls: set[str] = set()
    results: set[str] = set()
    for msg in messages:
        if msg.role == "assistant" and msg.tool_calls is not None:
            calls.update(key for key in _tool_call_ids(msg.tool_calls) if key)
        if _is_tool_result(msg):
            key = _tool_id(msg.tool_call_id)
            if key:
                results.add(key)
    return calls, results


def _tool_id(value: object) -> Optional[str]:
    # SQLite returns text even for integer IDs in serialized calls.
    if isinstance(value, str):
        return value
    if type(value) is int:
        return str(value)
    return None


def _tool_call_ids(tool_calls: object) -> Iterator[Optional[str]]:
    """Yield every ID, including a sentinel for each malformed call."""
    if isinstance(tool_calls, str):
        try:
            tool_calls = json.loads(tool_calls)
        except (ValueError, RecursionError):
            yield None
            return
    if tool_calls is None:
        return
    if not isinstance(tool_calls, list):
        yield None
        return
    for call in tool_calls:
        yield _tool_id(call.get("id")) if isinstance(call, dict) else None
