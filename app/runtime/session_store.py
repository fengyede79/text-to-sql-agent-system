"""Multi-turn session persistence for conversational Text-to-SQL queries.

Supports both an in-memory store (for tests and lightweight runs) and a
zero-dependency SQLite store (for local/production persistence across restarts).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass
class SessionTurn:
    """Single user-assistant turn stored for a query session."""

    turn_id: int
    raw_query: str
    effective_query: str
    action: str  # run_query | ask_clarification | direct_message | error
    created_at: float = field(default_factory=time.time)
    clarification_questions: list[str] = field(default_factory=list)
    missing_slots: list[str] = field(default_factory=list)
    final_sql: str | None = None
    row_count: int = 0
    summary: str | None = None


class SessionStore(Protocol):
    def get_history(self, session_id: str, limit: int = 6) -> list[SessionTurn]: ...

    def append_turn(self, session_id: str, turn: SessionTurn) -> None: ...

    def list_sessions(self, limit: int = 50) -> list[dict]: ...

    def delete_session(self, session_id: str) -> None: ...


class InMemorySessionStore:
    """Thread-safe in-memory session store."""

    def __init__(self, max_turns_per_session: int = 50) -> None:
        self._max_turns = max_turns_per_session
        self._lock = threading.Lock()
        self._sessions: dict[str, list[SessionTurn]] = {}

    def get_history(self, session_id: str, limit: int = 6) -> list[SessionTurn]:
        with self._lock:
            turns = list(self._sessions.get(session_id, []))
        return turns[-limit:] if limit > 0 else turns

    def append_turn(self, session_id: str, turn: SessionTurn) -> None:
        with self._lock:
            turns = self._sessions.setdefault(session_id, [])
            turns.append(turn)
            if len(turns) > self._max_turns:
                del turns[: len(turns) - self._max_turns]

    def list_sessions(self, limit: int = 50) -> list[dict]:
        with self._lock:
            items = []
            for sid, turns in self._sessions.items():
                if not turns:
                    continue
                items.append(
                    {
                        "session_id": sid,
                        "turn_count": len(turns),
                        "title": turns[0].raw_query[:60],
                        "updated_at": turns[-1].created_at,
                    }
                )
        items.sort(key=lambda item: item["updated_at"], reverse=True)
        return items[:limit]

    def delete_session(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)


class SQLiteSessionStore:
    """Zero-dependency SQLite-backed session store."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    turn_id INTEGER NOT NULL,
                    raw_query TEXT NOT NULL,
                    effective_query TEXT NOT NULL,
                    action TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    clarification_questions TEXT NOT NULL,
                    missing_slots TEXT NOT NULL,
                    final_sql TEXT,
                    row_count INTEGER NOT NULL DEFAULT 0,
                    summary TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_session_turns_sid ON session_turns(session_id, turn_id)"
            )

    def get_history(self, session_id: str, limit: int = 6) -> list[SessionTurn]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT turn_id, raw_query, effective_query, action, created_at,
                       clarification_questions, missing_slots, final_sql, row_count, summary
                FROM session_turns
                WHERE session_id = ?
                ORDER BY turn_id DESC
                LIMIT ?
                """,
                (session_id, max(1, limit)),
            ).fetchall()
        turns = [
            SessionTurn(
                turn_id=row["turn_id"],
                raw_query=row["raw_query"],
                effective_query=row["effective_query"],
                action=row["action"],
                created_at=row["created_at"],
                clarification_questions=json.loads(row["clarification_questions"]),
                missing_slots=json.loads(row["missing_slots"]),
                final_sql=row["final_sql"],
                row_count=row["row_count"],
                summary=row["summary"],
            )
            for row in reversed(rows)
        ]
        return turns

    def append_turn(self, session_id: str, turn: SessionTurn) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_turns (
                    session_id, turn_id, raw_query, effective_query, action, created_at,
                    clarification_questions, missing_slots, final_sql, row_count, summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    turn.turn_id,
                    turn.raw_query,
                    turn.effective_query,
                    turn.action,
                    turn.created_at,
                    json.dumps(turn.clarification_questions, ensure_ascii=False),
                    json.dumps(turn.missing_slots, ensure_ascii=False),
                    turn.final_sql,
                    turn.row_count,
                    turn.summary,
                ),
            )

    def list_sessions(self, limit: int = 50) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id,
                       COUNT(*) AS turn_count,
                       MIN(id) AS first_id,
                       MAX(created_at) AS updated_at
                FROM session_turns
                GROUP BY session_id
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (max(1, limit),),
            ).fetchall()
            result = []
            for row in rows:
                first_row = conn.execute(
                    "SELECT raw_query FROM session_turns WHERE id = ?",
                    (row["first_id"],),
                ).fetchone()
                result.append(
                    {
                        "session_id": row["session_id"],
                        "turn_count": row["turn_count"],
                        "title": (first_row["raw_query"] if first_row else "")[:60],
                        "updated_at": row["updated_at"],
                    }
                )
            return result

    def delete_session(self, session_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM session_turns WHERE session_id = ?", (session_id,))


def build_session_store(backend: str = "memory", sqlite_path: str = "logs/sessions.db") -> SessionStore:
    if backend == "sqlite":
        return SQLiteSessionStore(sqlite_path)
    return InMemorySessionStore()


def serialize_turn(turn: SessionTurn) -> dict:
    return asdict(turn)
