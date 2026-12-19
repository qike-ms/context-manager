"""Independent stores must agree on the schema and the first keyed append."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

import pytest

from context_manager import ContextStore, token_estimator
from context_manager.store import SCHEMA


def _populate_v5(path):
    # Use the pre-key messages layout without requiring SQLite DROP COLUMN.
    schema = SCHEMA.replace(
        "idempotency_key TEXT",
        "dropped_at REAL, dropped_by TEXT, drop_batch_id TEXT, token_estimate INTEGER",
    )
    with closing(sqlite3.connect(path)) as db:
        db.executescript("PRAGMA journal_mode=WAL;" + schema)
        db.executescript("""
            ALTER TABLE sessions ADD COLUMN model TEXT;
            INSERT INTO schema_version VALUES (5);
            INSERT INTO sessions(id, source, started_at, message_count, summary)
                VALUES ('s', 'dispatcher', 1, 1, 'prior summary');
            INSERT INTO messages(id, session_id, role, content, timestamp, token_estimate)
                VALUES (41, 's', 'user', 'original', 1, 17);
        """)


@pytest.mark.parametrize("populated", [False, True], ids=["fresh", "v5"])
def test_simultaneous_open_and_keyed_replay(tmp_path, monkeypatch, populated):
    monkeypatch.setattr(token_estimator, "_ENCODER", False)
    path = tmp_path / "store.db"
    if populated:
        _populate_v5(path)
    start = threading.Barrier(8, timeout=10)

    def append(_):
        start.wait()
        with ContextStore(path) as store:
            return store.append_idempotent("s", "user", "new", idempotency_key="key")

    with ThreadPoolExecutor(max_workers=start.parties) as pool:
        results = list(pool.map(append, range(start.parties)))
    assert sum(r.inserted for r in results) == 1
    assert len({r.message_id for r in results}) == 1

    with ContextStore(path) as store:
        replay = store.append_idempotent("s", "user", "changed", idempotency_key="key")
        assert not replay.inserted and replay.message_id == results[0].message_id
        expected = [(41, "original")] if populated else []
        expected.append((replay.message_id, "new"))
        messages = store.get_recent("s")
        assert [(m.id, m.content) for m in messages] == expected
        assert store.list_sessions()[0]["message_count"] == len(expected)
        if populated:
            assert store.get_summary("s") == "prior summary"
            assert messages[0].token_estimate == 17
        db = store.connection()
        assert db.execute("SELECT MAX(version) FROM schema_version").fetchone() == (6,)
        indexes = db.execute("PRAGMA index_list(messages)").fetchall()
        assert [(i[1], i[2], i[4]) for i in indexes if i[2]] == [
            ("idx_messages_session_idempotency", 1, 1)
        ]


def test_failed_upgrade_rolls_back_and_closes(tmp_path):
    path = tmp_path / "v5.db"
    _populate_v5(path)
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript("""
        CREATE TRIGGER stop_upgrade BEFORE INSERT ON schema_version
        WHEN NEW.version = 6 BEGIN SELECT RAISE(ABORT, 'upgrade failed'); END;
    """)
    trace = []
    db.set_trace_callback(trace.append)
    with patch.object(sqlite3, "connect", return_value=db):
        with pytest.raises(sqlite3.IntegrityError, match="upgrade failed"):
            ContextStore(path)
    assert trace.index("BEGIN IMMEDIATE") < trace.index("PRAGMA table_info(messages)")
    assert "ROLLBACK" in trace
    with closing(sqlite3.connect(path)) as check:
        columns = {r[1] for r in check.execute("PRAGMA table_info(messages)")}
        assert "idempotency_key" not in columns
        assert check.execute("SELECT MAX(version) FROM schema_version").fetchone() == (5,)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        db.execute("SELECT 1")


def test_wal_retry_stops_at_deadline(tmp_path):
    path = tmp_path / "busy.db"
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute("BEGIN EXCLUSIVE")
        with patch("context_manager.store.time") as clock:
            clock.monotonic.side_effect = [0, 0.01, 10]
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                ContextStore(path)
            clock.sleep.assert_called_once()


@pytest.mark.parametrize(
    "error", ["database is locked", "database table is locked", "disk I/O error"]
)
def test_wal_retries_only_lock_errors(tmp_path, monkeypatch, error):
    class FailOnce(sqlite3.Connection):
        attempts = 0

        def execute(self, sql, *args):
            if sql == "PRAGMA journal_mode=WAL":
                self.attempts += 1
                if self.attempts == 1:
                    raise sqlite3.OperationalError(error)
            return super().execute(sql, *args)

    path = tmp_path / "store.db"
    db = sqlite3.connect(path, factory=FailOnce, isolation_level=None)
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: db)
    if error == "disk I/O error":
        with pytest.raises(sqlite3.OperationalError, match=error):
            ContextStore(path)
        assert db.attempts == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    else:
        with ContextStore(path):
            assert db.attempts == 2
            assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
