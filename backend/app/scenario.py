"""Demo controls: the story clock and the events that people and other systems would cause.

These stand in for IT, Learning Operations and the ledger. The agent has no access to them.
"""

from datetime import datetime

from app.domain.models import PermissionState
from app.domain.profiles import profile_for
from app.domain.rules import PACIFIC
from app.evidence import EvidenceLog
from app.mocks.api import Outages
from app.mocks.database import MockDatabase

START = datetime(2027, 2, 26, 8, 45, tzinfo=PACIFIC)
DAY_ONE = datetime(2027, 3, 1, 9, 0, tzinfo=PACIFIC)
COURSES_REPORTED = datetime(2027, 3, 4, 10, 30, tzinfo=PACIFIC)
RECEIPT_RETURNED = datetime(2027, 3, 5, 11, 0, tzinfo=PACIFIC)
LEDGER_CONFIRMED = datetime(2027, 3, 8, 9, 0, tzinfo=PACIFIC)

JORDAN = "H-10482"
LEDGER_REPORTS = "Ledger reports"
PREPARATION = "Ledger journal preparation"
FIRST_COURSE = "Financial controls essentials"
SECOND_COURSE = "Segregation of duties"

STEPS = {
    "grant_access": "IT assigns Ledger reports",
    "day_one": "Start day one and record sign-ins",
    "courses_reported": "Both courses report a pass",
    "receipt_returned": "The missing completion ID arrives",
    "ledger_confirmed": "The ledger activates journal preparation",
}


class ScenarioError(Exception):
    """The step does not make sense yet."""


class Clock:
    """Story time. It only moves forward until the demo is reset."""

    def __init__(self) -> None:
        self._now = START

    def now(self) -> datetime:
        return self._now

    def advance_to(self, moment: datetime) -> None:
        self._now = max(self._now, moment)

    def reset(self) -> None:
        self._now = START


class Scenario:
    def __init__(self, database: MockDatabase, clock: Clock, outages: Outages, evidence: EvidenceLog) -> None:
        self._database = database
        self._clock = clock
        self._outages = outages
        self._evidence = evidence

    def completed(self) -> list[str]:
        with self._database.connect("identity") as db:
            assigned = {
                r["entitlement"]
                for r in db.execute("SELECT entitlement FROM assignments WHERE employee_id = ?", (JORDAN,))
            }
        with self._database.connect("training") as db:
            courses = {r["course"]: r for r in db.execute("SELECT * FROM courses WHERE employee_id = ?", (JORDAN,))}
        done = {
            "grant_access": LEDGER_REPORTS in assigned,
            "day_one": self._clock.now() >= DAY_ONE,
            "courses_reported": courses[FIRST_COURSE]["status"] == "passed",
            "receipt_returned": bool(courses[SECOND_COURSE]["completion_id"]),
            "ledger_confirmed": PREPARATION in assigned,
        }
        return [step for step in STEPS if done[step]]

    def run(self, step: str, preparation_state: PermissionState | None = None) -> None:
        if step not in STEPS:
            raise ScenarioError(f"Unknown step {step!r}")
        done = self.completed()
        if step in done and step != "day_one":
            raise ScenarioError("This step has already happened. Reset to run it again.")
        getattr(self, f"_{step}")(done, preparation_state)

    def _log(self, title: str, detail: str, actor: str, reference: str | None = None) -> None:
        self._evidence.record(
            employee_id=JORDAN,
            actor=actor,
            kind="scenario",
            title=title,
            detail=detail,
            outcome="ok",
            reference=reference,
        )

    def _grant_access(self, done: list[str], _: PermissionState | None) -> None:
        self._clock.advance_to(START.replace(hour=10, minute=10))
        active_on = max(self._clock.now().date(), DAY_ONE.date())
        with self._database.connect("identity") as db:
            db.execute(
                "INSERT INTO assignments VALUES (?, ?, 'IAM-904', ?)", (JORDAN, LEDGER_REPORTS, active_on.isoformat())
            )
        self._log("Ledger reports assigned", f"Active from {active_on:%B} {active_on.day}.", "IT Access", "IAM-904")

    def _day_one(self, done: list[str], _: PermissionState | None) -> None:
        """Record a sign-in for each assigned day-one tool. Running it again picks up late access."""
        self._clock.advance_to(DAY_ONE)
        now = self._clock.now()
        added = []
        with self._database.connect("hr") as db:
            people = db.execute("SELECT employee_id, job_code, start_date FROM workers ORDER BY employee_id").fetchall()
        with self._database.connect("identity") as db:
            for person in people:
                profile = profile_for(person["job_code"])
                if profile is None:
                    continue
                rows = db.execute(
                    "SELECT entitlement FROM assignments a WHERE employee_id = ? AND active_on <= ? AND NOT EXISTS "
                    "(SELECT 1 FROM sign_ins s WHERE s.employee_id = a.employee_id AND s.entitlement = a.entitlement) "
                    "ORDER BY receipt_id",
                    (person["employee_id"], now.date().isoformat()),
                ).fetchall()
                for row in rows:
                    if row["entitlement"] not in profile.day_one:
                        continue
                    count = db.execute("SELECT COUNT(*) AS n FROM sign_ins").fetchone()["n"]
                    receipt = f"SSO-{411 + count}"
                    db.execute(
                        "INSERT INTO sign_ins VALUES (?, ?, ?, ?, 1)",
                        (person["employee_id"], row["entitlement"], receipt, now.isoformat()),
                    )
                    if person["employee_id"] == JORDAN:
                        added.append((row["entitlement"], receipt))
        if not added:
            raise ScenarioError("There are no new sign-ins to record.")
        self._log("Sign-ins recorded", ", ".join(f"{name} ({receipt})" for name, receipt in added), "Identity system")

    def _courses_reported(self, done: list[str], _: PermissionState | None) -> None:
        if "day_one" not in done:
            raise ScenarioError("Start day one first.")
        self._clock.advance_to(COURSES_REPORTED)
        with self._database.connect("training") as db:
            for course, completion_id in ((FIRST_COURSE, "LMS-380"), (SECOND_COURSE, None)):
                db.execute(
                    "UPDATE courses SET status = 'passed', completion_id = ?, completed_at = ? "
                    "WHERE employee_id = ? AND course = ?",
                    (completion_id, self._clock.now().isoformat(), JORDAN, course),
                )
        self._log(
            "Two courses reported as passed", f"{SECOND_COURSE} has no completion ID.", "Learning portal", "LMS-380"
        )

    def _receipt_returned(self, done: list[str], _: PermissionState | None) -> None:
        if "courses_reported" not in done:
            raise ScenarioError("The courses must be reported first.")
        self._clock.advance_to(RECEIPT_RETURNED)
        with self._database.connect("training") as db:
            db.execute(
                "UPDATE courses SET completion_id = 'LMS-381', completed_at = ? WHERE employee_id = ? AND course = ?",
                (self._clock.now().isoformat(), JORDAN, SECOND_COURSE),
            )
        self._log("Completion ID confirmed", f"{SECOND_COURSE} now has its own ID.", "Learning Operations", "LMS-381")

    def _ledger_confirmed(self, done: list[str], preparation_state: PermissionState | None) -> None:
        if preparation_state is not PermissionState.ELIGIBLE:
            raise ScenarioError("The ledger releases preparation only when both courses are confirmed.")
        self._clock.advance_to(LEDGER_CONFIRMED)
        with self._database.connect("identity") as db:
            db.execute(
                "INSERT INTO assignments VALUES (?, ?, 'IAM-922', ?)",
                (JORDAN, PREPARATION, self._clock.now().date().isoformat()),
            )
        self._log("Journal preparation activated", "Approval rights were not issued.", "Ledger", "IAM-922")

    def reset(self) -> None:
        self._database.reset()
        self._clock.reset()
        self._outages.clear()
        self._evidence.clear()
