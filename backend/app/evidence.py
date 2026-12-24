"""Append-only evidence log, plus the review cases raised when a request needs a system owner."""

import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

FIRST_REVIEW_NUMBER = 87


class EvidenceEvent(BaseModel):
    id: int
    at: datetime
    employee_id: str | None
    actor: str
    kind: str  # check, decision, change, scenario
    title: str
    detail: str
    outcome: str
    rule: str | None = None
    reference: str | None = None


class ReviewCase(BaseModel):
    key: str
    employee_id: str
    entitlement: str
    outcome: str
    rule: str
    owner: str
    reason: str


def _without(row: sqlite3.Row, name: str) -> dict:
    return {key: value for key, value in dict(row).items() if key != name}


class EvidenceLog:
    def __init__(self, path: Path, now: Callable[[], datetime]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._now = now
        self._lock = threading.RLock()
        with self._connect() as db:
            db.executescript(
                """CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, at TEXT, employee_id TEXT, actor TEXT,
                    kind TEXT, title TEXT, detail TEXT, outcome TEXT, rule TEXT, reference TEXT);
                CREATE TABLE IF NOT EXISTS reviews (number INTEGER PRIMARY KEY, employee_id TEXT, entitlement TEXT,
                    outcome TEXT, rule TEXT, owner TEXT, reason TEXT, UNIQUE (employee_id, entitlement, outcome));"""
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = sqlite3.connect(self._path)
            connection.row_factory = sqlite3.Row
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    def record(
        self,
        *,
        employee_id: str | None,
        actor: str,
        kind: str,
        title: str,
        detail: str,
        outcome: str = "ok",
        rule: str | None = None,
        reference: str | None = None,
    ) -> None:
        row = (self._now().isoformat(), employee_id, actor, kind, title, detail, outcome, rule, reference)
        with self._connect() as db:
            db.execute(
                "INSERT INTO events (at, employee_id, actor, kind, title, detail, outcome, rule, reference) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )

    def events(self, employee_id: str | None = None) -> list[EvidenceEvent]:
        query, args = "SELECT * FROM events", ()
        if employee_id:
            query, args = f"{query} WHERE employee_id = ? OR employee_id IS NULL", (employee_id,)
        with self._connect() as db:
            return [EvidenceEvent(**dict(row)) for row in db.execute(f"{query} ORDER BY id", args)]

    def open_review(
        self, *, employee_id: str, entitlement: str, outcome: str, rule: str, owner: str, reason: str
    ) -> ReviewCase:
        """Raise a review case. Asking again returns the same case."""
        with self._connect() as db:
            last = db.execute("SELECT MAX(number) AS n FROM reviews").fetchone()["n"]
            number = (last or FIRST_REVIEW_NUMBER - 1) + 1
            db.execute(
                "INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?)",
                (number, employee_id, entitlement, outcome, rule, owner, reason),
            )
        return next(r for r in self.reviews(employee_id) if r.entitlement == entitlement and r.outcome == outcome)

    def reviews(self, employee_id: str) -> list[ReviewCase]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM reviews WHERE employee_id = ? ORDER BY number", (employee_id,)).fetchall()
        return [ReviewCase(key=f"REV-{row['number']}", **_without(row, "number")) for row in rows]

    def clear(self) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM events")
            db.execute("DELETE FROM reviews")
