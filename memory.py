"""Small, thread-safe persistence layer for Jarvis.

The desktop application sends requests from worker threads, so this module owns
the SQLite connection and serialises access to it.  It deliberately keeps data
inside one private application directory rather than alongside source code.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import threading
from typing import Iterable


DEFAULT_HOME = Path.home() / ".jarvis-ai"


class Memory:
    """SQLite-backed settings, conversations, tasks, notes, and audit events."""

    def __init__(self, home: str | os.PathLike[str] | None = None):
        configured = home or os.getenv("JARVIS_HOME")
        self.home = Path(configured).expanduser() if configured else DEFAULT_HOME
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.files = self.home / "files"
        self.files.mkdir(mode=0o700, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.home / "jarvis.sqlite", check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        with self._lock:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._create_schema()

    def _create_schema(self) -> None:
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due TEXT,
                done INTEGER NOT NULL DEFAULT 0,
                notified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                time TEXT NOT NULL
            );
            """
        )
        self._connection.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def save(self, key: str, value: object) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self._connection.commit()

    def run(self, statement: str, parameters: Iterable[object] = ()):
        """Execute one parameterised statement and return rows for read queries.

        Callers should always supply SQL values through ``parameters``.  This
        method is intentionally tiny because the rest of the application only
        needs a few fixed, parameterised queries.
        """
        if not statement or ";" in statement.strip().rstrip(";"):
            raise ValueError("Run exactly one SQL statement at a time.")
        with self._lock:
            cursor = self._connection.execute(statement, tuple(parameters))
            is_read = statement.lstrip().upper().startswith(("SELECT", "PRAGMA", "WITH"))
            rows = cursor.fetchall() if is_read else []
            if not is_read:
                self._connection.commit()
        return rows

    def remember(self, question: str, answer: str) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO chat(question, answer, created_at) VALUES(?, ?, ?)",
                (question, answer, self._now()),
            )
            self._connection.commit()

    def recent(self, limit: int = 8) -> list[tuple[str, str]]:
        limit = max(1, min(int(limit), 30))
        with self._lock:
            rows = self._connection.execute(
                "SELECT question, answer FROM chat ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [(str(row["question"]), str(row["answer"])) for row in reversed(rows)]

    def history(self, query: str = "") -> list[tuple[int, str, str]]:
        escaped = query.strip()
        with self._lock:
            rows = self._connection.execute(
                "SELECT id, question, answer FROM chat "
                "WHERE lower(question) LIKE lower(?) OR lower(answer) LIKE lower(?) "
                "ORDER BY id DESC LIMIT 100",
                (f"%{escaped}%", f"%{escaped}%"),
            ).fetchall()
        return [(int(row["id"]), str(row["question"]), str(row["answer"])) for row in rows]

    def due(self, current_time: str) -> list[tuple[int, str]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT id, title FROM tasks WHERE done = 0 AND notified = 0 "
                "AND due IS NOT NULL AND due <= ? ORDER BY due, id",
                (current_time,),
            ).fetchall()
        return [(int(row["id"]), str(row["title"])) for row in rows]

    def event(self, action: str) -> None:
        with self._lock:
            self._connection.execute("INSERT INTO events(action, time) VALUES(?, ?)", (action, self._now()))
            self._connection.commit()
