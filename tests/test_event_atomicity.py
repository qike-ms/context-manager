"""Exercise real SQLite trigger failures, including successful-looking no-ops."""

import sqlite3
from contextlib import closing

import pytest

from context_manager import ContextStore, OffloadPolicy, token_estimator


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(token_estimator, "_ENCODER", False)
    with ContextStore(tmp_path / "audit.db") as db:
        yield db


def snapshot(db):
    return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in ("sessions", "messages", "context_events", "offload_records")]


def fault(db, target, effect="IGNORE"):
    db.execute(f"CREATE TRIGGER fault BEFORE {target} BEGIN SELECT RAISE({effect}); END")


@pytest.mark.parametrize("table", ["sessions", "context_events"])
def test_ignored_standalone_insert_leaves_no_session_or_stale_id(store, table):
    db = store.connection()
    prior = store.record_event("other", "seed")
    before = snapshot(db)
    fault(db, f"INSERT ON {table}")
    with pytest.raises(sqlite3.IntegrityError):
        store.record_event("s", "custom")
    assert not db.in_transaction and snapshot(db) == before
    db.execute("DROP TRIGGER fault")
    new = store.record_event("s", "custom")
    assert new > prior and [e.id for e in store.iter_events("s")] == [new]


def test_record_event_keeps_caller_transaction(store):
    db = store.connection()
    fault(db, "INSERT ON context_events WHEN NEW.event_type = 'skip'")
    db.execute("BEGIN")
    store.ensure_session("caller")
    rid = store.record_event("good", "custom")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError):
        store.record_event("bad", "skip")
    assert db.in_transaction and snapshot(db) == before
    assert store.iter_events("good")[0].id == rid
    db.rollback()
    assert not store.list_sessions() and not store.iter_events("good")


@pytest.mark.parametrize("operation", ["rewind", "reset", "messages_dropped", "compaction_completed"])
@pytest.mark.parametrize("failure", ["event", "rollback", "summary", "message", "counter"])
def test_audited_mutation_rolls_back_and_retries(store, operation, failure):
    db = store.connection()
    ids = [store.append("s", "user", str(i)) for i in range(4)]
    store.set_summary("s", "old", ids[0])
    before = snapshot(db)
    compact = operation == "compaction_completed"

    def mutate():
        if compact:
            # The prefix includes an earlier summary, not just this delta.
            return store.commit_compaction_summary(
                "s", "new", ids[2], 1, ids[1:3], delete_summarized=True, event_metadata={}
            )
        if operation == "reset":
            return store.reset("s", reason="test")
        if operation == "rewind":
            return store.pop_last_n("s", 2)
        return store.drop_messages("s", ids[2:])

    if failure == "message":
        verb = "DELETE" if compact or operation == "messages_dropped" else "UPDATE OF dropped_at"
        fault(db, f"{verb} ON messages WHEN OLD.id = {ids[2]}")
    elif failure in ("summary", "counter"):
        column = "summary" if failure == "summary" else "message_count"
        fault(db, f"UPDATE OF {column} ON sessions")
    else:
        effect = "ROLLBACK, 'audit fault'" if failure == "rollback" else "IGNORE"
        fault(db, f"INSERT ON context_events WHEN NEW.event_type = '{operation}'", effect)

    with pytest.raises(sqlite3.IntegrityError, match="^audit fault$" if failure == "rollback" else None):
        mutate()
    assert not db.in_transaction and snapshot(db) == before
    db.execute("DROP TRIGGER fault")
    result = mutate()
    if compact:
        assert result is True
        assert store.get_compaction_state("s") == ("new", ids[2], 2)
        live = ids[3:]
    else:
        assert result == (4 if operation == "reset" else 2)
        assert store.get_compaction_state("s") == (None, None, 2)
        live = [] if operation == "reset" else ids[:2]
    assert [m.id for m in store.get_all("s")] == live
    assert store.list_sessions()[0]["message_count"] == len(live)
    expected = [operation] if compact else ["summary_invalidated", operation]
    assert [e.event_type for e in store.iter_events("s")] == expected


@pytest.mark.parametrize("event", ["summary_invalidated", "messages_dropped", "compaction_completed"])
def test_failed_delete_preserves_offload_until_retry(store, tmp_path, event):
    store.set_offload_policy(OffloadPolicy(enabled=True, threshold_tokens=1, root_dir=tmp_path))
    body = "payload\n" * 100
    mid = store.append("s", "tool", body)
    path = store.get_offload(mid).path
    db = store.connection()
    before = snapshot(db)

    def delete():
        if event == "compaction_completed":
            return store.commit_compaction_summary(
                "s", "summary", mid, 0, [mid], delete_summarized=True, event_metadata={}
            )
        return store.drop_messages("s", [mid])

    fault(db, f"INSERT ON context_events WHEN NEW.event_type = '{event}'")
    with pytest.raises(sqlite3.IntegrityError):
        delete()
    assert not db.in_transaction and snapshot(db) == before
    assert store.read_offload(mid) == body
    db.execute("DROP TRIGGER fault")
    assert delete()
    assert store.get_offload(mid).deleted and not path.exists()


@pytest.mark.parametrize("target", [
    "INSERT ON messages", "UPDATE OF message_count ON sessions", "UPDATE OF content ON messages",
    "INSERT ON offload_records", "INSERT ON context_events",
])
def test_ignored_offload_write_allows_keyed_retry(store, tmp_path, target):
    store.set_offload_policy(OffloadPolicy(enabled=True, threshold_tokens=1, root_dir=tmp_path))
    db = store.connection()
    before = snapshot(db)
    body = "payload\n" * 100

    def append():
        return store.append_idempotent("s", "tool", body, idempotency_key="k")

    fault(db, target)
    with pytest.raises(sqlite3.IntegrityError):
        append()
    assert not db.in_transaction and snapshot(db) == before
    assert not list(tmp_path.rglob("msg_*.txt"))
    db.execute("DROP TRIGGER fault")
    result = append()
    assert result.inserted and not append().inserted
    assert store.read_offload(result.message_id) == body
    assert [e.event_type for e in store.iter_events("s")] == ["offload"]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_reject_nonfinite_event_before_persisting_session(store, value):
    with pytest.raises(ValueError):
        store.record_event("s", "custom", {"nested": [value]})
    assert not store.list_sessions() and not store.iter_events("s")


@pytest.mark.parametrize("encoding,bad", [
    ("UTF-8", b'{"key":"\xff"}'), ("UTF-8", '{"nested":[NaN]}'),
    ("UTF-8", '{"nested":[Infinity]}'), ("UTF-8", '{"nested":[-Infinity]}'),
    ("UTF-16le", "{bad"), ("UTF-16be", "[]"),
])
def test_corrupt_metadata_is_local_to_one_event(tmp_path, encoding, bad):
    path = tmp_path / "encoded.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA encoding='{encoding}'")
        db.execute("CREATE TABLE fixture(id INTEGER)")
    with ContextStore(path) as store:
        ids = [store.record_event("s", "custom", {"n": n}) for n in range(3)]
        db = store.connection()
        assert db.execute("PRAGMA encoding").fetchone() == (encoding,)
        db.execute("UPDATE context_events SET metadata = CAST(? AS TEXT) WHERE id = ?", (bad, ids[1]))
        db.execute("UPDATE context_events SET metadata = ? WHERE id = ?", ('{"ok":"café ☀"}', ids[2]))
        events = store.iter_events("s")
        assert [e.id for e in events] == ids
        assert [e.metadata for e in events] == [{"n": 0}, {}, {"ok": "café ☀"}]
