"""SQLite storage for the mock systems. Each system has its own file and knows nothing of the others."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.mocks import seed

SCHEMAS = {
    "hr": """
        CREATE TABLE workers (employee_id TEXT PRIMARY KEY, name TEXT, job_code TEXT, job_title TEXT,
            department TEXT, level TEXT, manager TEXT, start_date TEXT, work_state TEXT, work_mode TEXT,
            employee_type TEXT);""",
    "identity": """
        CREATE TABLE inventories (employee_id TEXT PRIMARY KEY, record_id TEXT);
        CREATE TABLE assignments (employee_id TEXT, entitlement TEXT, receipt_id TEXT UNIQUE, active_on TEXT,
            PRIMARY KEY (employee_id, entitlement));
        CREATE TABLE sign_ins (employee_id TEXT, entitlement TEXT, receipt_id TEXT UNIQUE, at TEXT,
            success INTEGER, PRIMARY KEY (employee_id, entitlement));""",
    "training": """
        CREATE TABLE courses (employee_id TEXT, course TEXT, due TEXT, status TEXT, completion_id TEXT,
            completed_at TEXT, PRIMARY KEY (employee_id, course));""",
    "tickets": """
        CREATE TABLE tickets (key TEXT PRIMARY KEY, employee_id TEXT, summary TEXT, status TEXT);
        CREATE TABLE comments (id INTEGER PRIMARY KEY, key TEXT, body TEXT);""",
}


class MockDatabase:
    """One SQLite file per system, reset by reloading the starting data."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._lock = threading.RLock()
        directory.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self, system: str) -> Iterator[sqlite3.Connection]:
        if system not in SCHEMAS:
            raise ValueError(f"Unknown system {system!r}")
        with self._lock:
            connection = sqlite3.connect(self._directory / f"mock_{system}.sqlite")
            connection.row_factory = sqlite3.Row
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    def reset(self) -> None:
        with self._lock:
            for system, schema in SCHEMAS.items():
                with self.connect(system) as db:
                    tables = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                    for table in tables:
                        db.execute(f'DROP TABLE "{table["name"]}"')
                    db.executescript(schema)
            self._load_seed()

    def _load_seed(self) -> None:
        with self.connect("hr") as db:
            db.executemany(f"INSERT INTO workers VALUES ({','.join('?' * 11)})", seed.HIRES)
        with self.connect("identity") as db:
            db.executemany("INSERT INTO inventories VALUES (?, ?)", seed.INVENTORY_IDS.items())
            db.executemany("INSERT INTO assignments VALUES (?, ?, ?, ?)", seed.ASSIGNMENTS)
        with self.connect("training") as db:
            rows = [
                (e, course, due, "not_started", None, None)
                for e, items in seed.COURSES.items()
                for course, due in items
            ]
            db.executemany("INSERT INTO courses VALUES (?, ?, ?, ?, ?, ?)", rows)
        with self.connect("tickets") as db:
            for key, employee_id, summary, status, comment in seed.TICKETS:
                db.execute("INSERT INTO tickets VALUES (?, ?, ?, ?)", (key, employee_id, summary, status))
                db.execute("INSERT INTO comments (key, body) VALUES (?, ?)", (key, comment))
