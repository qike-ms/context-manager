"""Production compatibility and offline candidate tail selection."""

import json

import pytest

from context_manager import Compactor, CompactorConfig, ContextStore, Message
from context_manager.compactor import TailSelection, select_compaction_head_tail
from context_manager.evaluation.tail_candidate import select_candidate_head_tail


@pytest.fixture
def store(tmp_path):
    db = ContextStore(tmp_path / "tail.db")
    yield db
    db.close()


def test_delete_summarized_removes_prior_rows_not_in_current_head_ids(store):
    old = store.append("s", "user", "already summarized")
    other = store.append("other", "user", "unrelated")
    current = store.append("s", "user", "new head")
    tail = store.append("s", "user", "keep")
    assert store.commit_compaction_summary("s", "first", old, 0, [old])
    assert [m.id for m in store.get_all("s")] == [old, current, tail]

    # Only the delta is guarded, but deletion covers the entire new watermark.
    assert store.commit_compaction_summary(
        "s", "second", current, 1, [current], delete_summarized=True
    )
    assert [m.id for m in store.get_all("s")] == [tail]
    assert [m.id for m in store.get_all("other")] == [other]
    assert store.get_compaction_state("s") == ("second", current, 2)
    context = store.assemble_context("s")
    assert "second" in context[0]["content"]
    assert context[1:] == [{"role": "user", "content": "keep"}]


@pytest.mark.asyncio
@pytest.mark.parametrize("budget", [None, 0])
async def test_no_session_usage_scan_without_ratio(store, monkeypatch, budget):
    first = store.append("s", "user", "old")
    last = store.append("s", "user", "new")
    monkeypatch.setattr(store, "token_usage", lambda sid: pytest.fail("unneeded scan"))

    async def summarize(messages, prior):
        assert [m.id for m in messages] == (
            [first] if budget is None else [first, last]
        )
        return "summary"

    cfg = CompactorConfig(
        min_messages_to_summarize=2, keep_verbatim_n=1, keep_verbatim_tokens=budget
    )
    await Compactor(store, summarize, cfg)._compact_one("s")
    started, completed = store.iter_events("s")
    for event in (started, completed):
        assert event.metadata["tail_token_budget"] == budget
        assert event.metadata["tail_tokens"] == budget
        assert event.metadata["tail_selection_strategy"] == (
            "count" if budget is None else "token_budget"
        )
        assert event.metadata["tail_selection_fallback_reason"] is None
        assert event.metadata["tail_selection_stopped_reason"] == (
            None if budget is None else "token_budget_exhausted"
        )


def row(role, tokens=1, **kwargs):
    return Message(role=role, token_estimate=tokens, **kwargs)


def select(delta, *, budget=None, keep=1):
    cfg = CompactorConfig(keep_verbatim_tokens=budget, keep_verbatim_n=keep)
    return select_candidate_head_tail(delta, cfg, window_size=None)


@pytest.mark.parametrize("encoded", [False, True])
@pytest.mark.parametrize("budget", [None, 6, 5])
def test_overlapping_tool_exchanges_across_users_are_atomic(encoded, budget):
    calls = [{"id": "a"}]
    delta = [
        row("user"),
        row("user"),
        row("assistant", tool_calls=json.dumps(calls) if encoded else calls),
        row("user"),
        row("assistant", tool_calls=[{"id": "b"}]),
        row("tool", tool_call_id="a"),
        row("tool", tool_call_id="b"),
    ]
    result = select(delta, budget=budget)
    start = len(delta) if budget == 5 else 1
    assert result == TailSelection(
        delta[:start],
        delta[start:],
        "count" if budget is None else "token_budget",
        token_budget=budget,
        tail_tokens=0 if budget == 5 else budget,
        stopped_reason=None if budget is None else "token_budget_exhausted",
    )
    assert all(a is b for a, b in zip(result.head + result.tail, delta))


@pytest.mark.parametrize("calls", ["[", "{}", [None], [{}], [{"id": ""}], [{"id": []}]])
def test_malformed_calls_stop_at_their_turn_not_the_newer_turn(calls):
    delta = [row("assistant", tool_calls=calls), row("user")]
    result = select(delta, budget=10)
    assert result.tail == delta[1:]
    assert result.stopped_reason == "incomplete_tool_history"


@pytest.mark.parametrize(
    "calls, results",
    [
        ([{"id": "x"}, {"id": "x"}], ["x"]),
        ([{"id": "x"}], ["x", "x"]),
        ([{"id": "x"}, {}], ["x"]),
    ],
)
def test_matching_sets_do_not_imply_complete_history(calls, results):
    delta = [row("assistant", tool_calls=calls)]
    delta.extend(row("tool", tool_call_id=key) for key in results)
    result = select(delta)
    assert result.tail == []
    assert result.stopped_reason == "incomplete_tool_history"


def test_pending_call_in_merged_group_blocks_fallback_but_not_newer_turn():
    delta = [
        row("assistant", tool_calls=[{"id": "a"}]),
        row("user", tokens=None),
        row("assistant", tool_calls=[{"id": "b"}]),
        row("tool", tool_call_id="a"),
        row("user"),
    ]
    assert select(delta, budget=10) == TailSelection(
        delta[:-1],
        delta[-1:],
        "token_budget",
        10,
        1,
        stopped_reason="incomplete_tool_history",
    )


def test_fallback_restarts_count_and_reports_only_final_tail_tokens():
    delta = [
        row("user", tokens=None),
        row("user"),
        row("assistant", tool_calls='[{"id":7}]'),
        row("tool", tool_call_id="7"),
        row("user", tokens=2),
    ]
    assert select(delta, budget=10) == TailSelection(
        delta[:-1], delta[-1:], "count_fallback", 10, 2, "missing_token_estimate"
    )
    assert select(delta, budget=2).strategy == "token_budget"


@pytest.mark.parametrize("budget", [None, 10])
def test_pinning_expands_transitive_tool_history_even_on_fallback(budget):
    delta = [
        row("user"),
        row("user"),
        row("assistant", tool_calls='[{"id":"a"}]'),
        row("user"),
        row("tool", tool_call_id="a"),
        row("assistant", tool_calls=[{"id": "b"}]),
        row("system"),
        row("tool", tool_call_id="b"),
        row("user", tokens=None),
    ]
    assert select(delta, budget=budget) == TailSelection(
        delta[:1],
        delta[1:],
        "count" if budget is None else "count_fallback",
        token_budget=budget,
        tail_tokens=None,
        fallback_reason=None if budget is None else "missing_token_estimate",
        stopped_reason="pinned_system_message",
    )


@pytest.mark.parametrize("calls", [None, "null", [], "[]"])
def test_absent_and_empty_calls_are_equivalent(calls):
    delta = [row("user"), row("assistant", tool_calls=calls)]
    assert select(delta) == TailSelection([], delta, "count")


@pytest.mark.parametrize("estimate", [None, 1])
@pytest.mark.parametrize("budget", [None, 100])
def test_exchange_crossing_system_is_pinned_not_an_invitation_to_scan_older_rows(
    estimate, budget
):
    delta = [
        row("user", tokens=None),
        row("user"),
        row("assistant", tool_calls=[{"id": "x"}]),
        row("system"),
        row("tool", tokens=estimate, tool_call_id="x"),
    ]
    assert select(delta, budget=budget, keep=10) == TailSelection(
        delta[:1],
        delta[1:],
        "count" if budget is None else "token_budget",
        token_budget=budget,
        tail_tokens=4 if budget and estimate else None,
        stopped_reason="pinned_system_message",
    )


def test_result_before_call_is_not_a_complete_turn():
    delta = [row("tool", tool_call_id="x"), row("assistant", tool_calls=[{"id": "x"}])]
    assert select(delta) == TailSelection(
        delta, [], "count", stopped_reason="incomplete_tool_history"
    )


@pytest.mark.parametrize("reversed_pair", [True, False])
def test_pin_keeps_available_counterpart_for_out_of_order_or_duplicate_result(
    reversed_pair,
):
    call = row("assistant", tool_calls='[{"id":"x"}]')
    result = row("tool", tool_call_id="x")
    prefix = [result] if reversed_pair else [call, result]
    after = call if reversed_pair else row("tool", tool_call_id="x")
    delta = [row("user"), row("user"), *prefix, row("system"), after]
    assert select(delta, keep=0) == TailSelection(
        delta[:1], delta[1:], "count", stopped_reason="pinned_system_message"
    )


@pytest.mark.parametrize("budget", [None, 0, 100])
def test_reused_id_pins_only_the_exchange_crossing_the_instruction(budget):
    delta = [
        row("user"),
        row("assistant", tool_calls=[{"id": "x"}]),
        row("tool", tool_call_id="x"),
        row("user"),
        row("assistant", tool_calls='[{"id":"x"}]'),
        row("system"),
        row("tool", tool_call_id="x"),
    ]
    assert select(delta, budget=budget, keep=0) == TailSelection(
        delta[:3],
        delta[3:],
        "count" if budget is None else "token_budget",
        token_budget=budget,
        tail_tokens=None if budget is None else 4,
        stopped_reason="pinned_system_message",
    )


def test_candidate_uses_tighter_of_window_and_absolute_budgets():
    delta = [row("user", tokens=3), row("user", tokens=2)]
    cfg = CompactorConfig(keep_verbatim_tokens=5, keep_verbatim_window_ratio=0.25)
    assert select_candidate_head_tail(delta, cfg, window_size=8) == TailSelection(
        delta[:1], delta[1:], "token_budget", 2, 2, stopped_reason="token_budget_exhausted"
    )
    assert select_candidate_head_tail(delta, cfg, window_size=40) == TailSelection(
        [], delta, "token_budget", 5, 5
    )


@pytest.mark.asyncio
async def test_active_selector_and_compactor_still_stop_at_cross_turn_result(store):
    store.append("s", "user", "start")
    store.append("s", "assistant", tool_calls=[{"id": "x"}])
    store.append("s", "user", "follow up")
    last = store.append("s", "tool", "result", tool_call_id="x")
    delta = store.get_compaction_delta("s", None, None)
    cfg = CompactorConfig(keep_verbatim_n=1, min_messages_to_summarize=1)

    # Only the offline candidate merges the two turns into a single unit.
    assert select_candidate_head_tail(delta, cfg, window_size=None) == TailSelection(
        [], delta, "count"
    )
    assert select_compaction_head_tail(delta, cfg, window_size=None) == TailSelection(
        delta, [], "count", stopped_reason="incomplete_tool_history"
    )

    async def summarize(messages, prior):
        assert [m.id for m in messages] == [m.id for m in delta]
        return "summary"

    await Compactor(store, summarize, cfg)._compact_one("s")
    assert store.get_compaction_state("s") == ("summary", last, 1)
    started, completed = store.iter_events("s")
    for event in (started, completed):
        assert event.metadata["kept_verbatim_count"] == 0
        assert event.metadata["tail_selection_stopped_reason"] == "incomplete_tool_history"
