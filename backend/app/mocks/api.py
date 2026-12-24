"""HTTP APIs for the mock HR, identity, training and ticket systems.

They are a separate app from the product API. Each can be taken offline to test how the agent copes.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from app.mocks import seed
from app.mocks.database import MockDatabase

SYSTEMS = ("hr", "identity", "training", "tickets")


class TicketCreate(BaseModel):
    employee_id: str
    summary: str
    comment: str


class TicketUpdate(BaseModel):
    status: str
    comment: str


class Outages:
    """Which mock systems are currently switched off."""

    def __init__(self) -> None:
        self._down: set[str] = set()

    def set(self, system: str, down: bool) -> None:
        if system not in SYSTEMS:
            raise ValueError(f"Unknown system {system!r}")
        (self._down.add if down else self._down.discard)(system)

    def is_down(self, system: str) -> bool:
        return system in self._down

    def as_dict(self) -> dict[str, bool]:
        return {system: system in self._down for system in SYSTEMS}

    def clear(self) -> None:
        self._down.clear()


def create_mock_app(database: MockDatabase, outages: Outages, now: Callable[[], datetime]) -> FastAPI:
    app = FastAPI(title="Mock business systems", docs_url=None, redoc_url=None, openapi_url=None)

    def online(system: str) -> list:
        def check() -> None:
            if outages.is_down(system):
                raise HTTPException(503, f"The {system} system is not responding")

        return [Depends(check)]

    @app.get("/hr/workers", dependencies=online("hr"))
    def list_workers() -> list[dict]:
        with database.connect("hr") as db:
            return [dict(row) for row in db.execute("SELECT * FROM workers ORDER BY employee_id")]

    @app.get("/hr/workers/{employee_id}", dependencies=online("hr"))
    def get_worker(employee_id: str) -> dict:
        with database.connect("hr") as db:
            row = db.execute("SELECT * FROM workers WHERE employee_id = ?", (employee_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Worker not found")
        return dict(row)

    @app.get("/identity/users/{employee_id}/access", dependencies=online("identity"))
    def get_access(employee_id: str) -> dict:
        with database.connect("identity") as db:
            record = db.execute("SELECT * FROM inventories WHERE employee_id = ?", (employee_id,)).fetchone()
            if record is None:
                raise HTTPException(404, "Identity not found")
            assignments = db.execute(
                "SELECT entitlement, receipt_id, active_on FROM assignments WHERE employee_id = ? ORDER BY receipt_id",
                (employee_id,),
            ).fetchall()
            sign_ins = db.execute(
                "SELECT entitlement, receipt_id, at, success FROM sign_ins WHERE employee_id = ? ORDER BY receipt_id",
                (employee_id,),
            ).fetchall()
        return {
            "employee_id": employee_id,
            "record_id": record["record_id"],
            "checked_at": now().isoformat(),
            "complete": True,
            "assignments": [dict(row) for row in assignments],
            "sign_ins": [dict(row) for row in sign_ins],
        }

    @app.get("/training/learners/{employee_id}/courses", dependencies=online("training"))
    def get_courses(employee_id: str) -> list[dict]:
        with database.connect("training") as db:
            rows = db.execute("SELECT * FROM courses WHERE employee_id = ? ORDER BY due, course", (employee_id,))
            return [{**dict(row), "video_url": seed.video_url(row["course"])} for row in rows]

    def ticket_view(db, row) -> dict:
        comment = db.execute(
            "SELECT body FROM comments WHERE key = ? ORDER BY id DESC LIMIT 1", (row["key"],)
        ).fetchone()
        return {**dict(row), "latest_comment": comment["body"] if comment else None}

    @app.get("/tickets", dependencies=online("tickets"))
    def find_tickets(employee_id: str) -> list[dict]:
        with database.connect("tickets") as db:
            rows = db.execute("SELECT * FROM tickets WHERE employee_id = ? ORDER BY key", (employee_id,)).fetchall()
            return [ticket_view(db, row) for row in rows]

    @app.post("/tickets", status_code=201, dependencies=online("tickets"))
    def create_ticket(body: TicketCreate) -> dict:
        with database.connect("tickets") as db:
            last = db.execute("SELECT MAX(CAST(SUBSTR(key, 4) AS INTEGER)) AS n FROM tickets").fetchone()["n"]
            key = f"IT-{(last or 2040) + 1}"
            db.execute("INSERT INTO tickets VALUES (?, ?, ?, 'Open')", (key, body.employee_id, body.summary))
            db.execute("INSERT INTO comments (key, body) VALUES (?, ?)", (key, body.comment))
            row = db.execute("SELECT * FROM tickets WHERE key = ?", (key,)).fetchone()
            return ticket_view(db, row)

    @app.patch("/tickets/{key}", dependencies=online("tickets"))
    def update_ticket(key: str, body: TicketUpdate) -> dict:
        with database.connect("tickets") as db:
            changed = db.execute("UPDATE tickets SET status = ? WHERE key = ?", (body.status, key)).rowcount
            if not changed:
                raise HTTPException(404, "Ticket not found")
            db.execute("INSERT INTO comments (key, body) VALUES (?, ?)", (key, body.comment))
            row = db.execute("SELECT * FROM tickets WHERE key = ?", (key,)).fetchone()
            return ticket_view(db, row)

    return app
