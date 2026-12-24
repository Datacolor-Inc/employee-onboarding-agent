"""Facts exchanged between the connectors, the rules and the agent."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Hire(BaseModel):
    employee_id: str
    name: str
    job_code: str
    job_title: str
    department: str
    level: str
    manager: str
    start_date: date
    work_state: str
    work_mode: str
    employee_type: str


class Assignment(BaseModel):
    entitlement: str
    receipt_id: str
    active_on: date


class SignIn(BaseModel):
    entitlement: str
    receipt_id: str
    at: datetime
    success: bool


class Inventory(BaseModel):
    """What the identity system says one person can use."""

    employee_id: str
    record_id: str
    checked_at: datetime
    complete: bool
    assignments: list[Assignment] = Field(default_factory=list)
    sign_ins: list[SignIn] = Field(default_factory=list)


class CourseRecord(BaseModel):
    employee_id: str
    course: str
    due: date
    video_url: str | None = None
    status: str  # not_started, in_progress or passed
    completion_id: str | None = None
    completed_at: datetime | None = None


class Ticket(BaseModel):
    key: str
    employee_id: str
    summary: str
    status: str
    is_closed: bool
    url: str | None = None
    latest_comment: str | None = None


class ToolState(StrEnum):
    MISSING = "missing"
    ASSIGNED = "assigned"  # assigned and inactive before the start date
    AWAITING_SIGN_IN = "awaiting_sign_in"
    VERIFIED = "verified"
    ACTIVE_EARLY = "active_early"
    ACTIVE_LATE = "active_late"  # assigned, but only from a date after it is needed
    UNVERIFIED = "unverified"


class ReadinessStatus(StrEnum):
    ROLE_UNRESOLVED = "role_unresolved"
    UNVERIFIED = "unverified"
    GAP = "gap"
    STAGED = "staged"
    AWAITING_SIGN_IN = "awaiting_sign_in"
    READY = "ready"


class ToolCheck(BaseModel):
    entitlement: str
    state: ToolState
    receipt_id: str | None = None


class Readiness(BaseModel):
    status: ReadinessStatus
    summary: str
    tools: list[ToolCheck] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    evidence_id: str | None = None
    owner: str | None = None

    @property
    def confirmed(self) -> int:
        good = {ToolState.ASSIGNED, ToolState.VERIFIED, ToolState.AWAITING_SIGN_IN}
        return sum(tool.state in good for tool in self.tools)


class CourseCheck(BaseModel):
    course: str
    verified: bool
    completion_id: str | None = None
    completed_on: date | None = None
    note: str


class TrainingCheck(BaseModel):
    complete: bool
    courses: list[CourseCheck]


class PermissionState(StrEnum):
    UNVERIFIED = "unverified"
    HELD = "held"
    ELIGIBLE = "eligible"
    ACTIVE = "active"
    MISMATCH = "mismatch"


class PermissionCheck(BaseModel):
    entitlement: str
    state: PermissionState
    rule: str
    note: str
    receipt_id: str | None = None


class Decision(BaseModel):
    """The rules engine's answer to one proposed action."""

    allowed: bool
    outcome: str  # allowed, blocked, held, needs_owner or no_action
    rule: str
    reason: str
    route_to: str | None = None
