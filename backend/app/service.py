"""Onboarding service: gathers fresh facts through the connectors and applies the rules.

Both the agent's tools and the screens use this, so nothing can change a system without a rule check.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app.connectors.base import (
    ConnectorError,
    HRConnector,
    IdentityConnector,
    NotFoundError,
    TicketConnector,
    TrainingConnector,
    valid_employee_id,
)
from app.domain import rules
from app.domain.models import (
    CourseRecord,
    Decision,
    Hire,
    Inventory,
    PermissionCheck,
    Readiness,
    Ticket,
    TrainingCheck,
)
from app.domain.profiles import AccessProfile, known_entitlements, profile_for
from app.evidence import EvidenceLog, ReviewCase

AGENT = "Onboarding agent"
COMMENT_PREFIX = "[Onboarding agent]"
MAX_MESSAGE = 600
LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


class ActionResult(BaseModel):
    decision: Decision
    ticket: Ticket | None = None
    review: ReviewCase | None = None


class Snapshot(BaseModel):
    """Everything the screens show about one hire, as the rules see it right now."""

    now: datetime
    hire: Hire | None = None
    readiness: Readiness | None = None
    training: TrainingCheck | None = None
    courses: list[CourseRecord] = Field(default_factory=list)
    permissions: list[PermissionCheck] = Field(default_factory=list)
    ticket: Ticket | None = None
    reviews: list[ReviewCase] = Field(default_factory=list)
    problems: dict[str, str] = Field(default_factory=dict)


def last_working_day_before(day: date) -> date:
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _long_date(day: date) -> str:
    return f"{day:%A, %B} {day.day}, {day.year}"


def clean_message(message: str, missing: list[str]) -> str | None:
    """Tidy the AI's ticket message. None means it is unusable and the standard wording is used instead."""
    text = " ".join(LINK.sub("", message or "").replace("@", "").split())
    if len(text) > MAX_MESSAGE:
        cut = text.rfind(". ", 0, MAX_MESSAGE)
        text = text[: cut + 1] if cut > 0 else ""
    # A message that leaves out what is missing would not help IT.
    if not text or any(name.lower() not in text.lower() for name in missing):
        return None
    return text


class OnboardingService:
    def __init__(
        self,
        hr: HRConnector,
        identity: IdentityConnector,
        training: TrainingConnector,
        tickets: TicketConnector,
        evidence: EvidenceLog,
        now: Callable[[], datetime],
    ) -> None:
        self.hr = hr
        self.identity = identity
        self.training = training
        self.tickets = tickets
        self.evidence = evidence
        self.now = now
        self._writes = asyncio.Lock()

    async def inventory(self, employee_id: str) -> Inventory:
        return await self.identity.get_inventory(employee_id)

    async def _inventory_or_none(self, employee_id: str) -> Inventory | None:
        try:
            return await self.identity.get_inventory(employee_id)
        except ConnectorError:
            return None

    async def _training_or_none(self, hire: Hire, profile: AccessProfile) -> TrainingCheck | None:
        try:
            records = await self.training.get_courses(hire.employee_id)
        except ConnectorError:
            return None
        return rules.evaluate_training(hire, profile, records)

    async def snapshot(self, employee_id: str) -> Snapshot:
        employee_id = valid_employee_id(employee_id)
        problems: dict[str, str] = {}

        async def attempt[T](system: str, call: Awaitable[T]) -> T | None:
            try:
                return await call
            except ConnectorError as error:
                problems[system] = str(error)
                return None

        hire, inventory, courses, ticket = await asyncio.gather(
            attempt("hr", self.hr.get_hire(employee_id)),
            attempt("identity", self.identity.get_inventory(employee_id)),
            attempt("training", self.training.get_courses(employee_id)),
            attempt("tickets", self.tickets.find(employee_id)),
        )
        result = Snapshot(
            now=self.now(),
            hire=hire,
            courses=courses or [],
            ticket=ticket,
            reviews=self.evidence.reviews(employee_id),
            problems=problems,
        )
        if hire is None:
            return result
        profile, today = profile_for(hire.job_code), self.now().date()
        result.readiness = rules.evaluate_readiness(hire, profile, inventory, today)
        if profile:
            if courses is not None:
                result.training = rules.evaluate_training(hire, profile, courses)
            result.permissions = [
                rules.evaluate_permission(name, hire, profile, inventory, result.training, today)
                for name in profile.after_training
            ]
        return result

    async def _readiness(self, employee_id: str) -> tuple[Hire, Readiness]:
        hire = await self.hr.get_hire(employee_id)
        inventory = await self._inventory_or_none(employee_id)
        return hire, rules.evaluate_readiness(hire, profile_for(hire.job_code), inventory, self.now().date())

    async def assess(self, employee_id: str, inventory: Inventory) -> Readiness | None:
        """Judge an identity record that was just read. None if the hire cannot be confirmed."""
        try:
            hire = await self.hr.get_hire(employee_id)
        except ConnectorError:
            return None
        return rules.evaluate_readiness(hire, profile_for(hire.job_code), inventory, self.now().date())

    def _ticket_comment(self, hire: Hire, readiness: Readiness, message: str) -> str:
        """The AI writes the message. Code adds the verified facts, so the ticket never depends on its wording."""
        deadline, today = last_working_day_before(hire.start_date), self.now().date()
        due = f"needed by {_long_date(deadline)}" if today <= deadline else "needed now, the start date has arrived"
        standard = (
            f"{hire.name} ({hire.employee_id}) starts on {_long_date(hire.start_date)} and the access setup is "
            f"incomplete. {readiness.summary} Please keep this ticket open until the identity system confirms it."
        )
        return (
            f"{COMMENT_PREFIX} {clean_message(message, readiness.missing) or standard}\n"
            f"Verified: identity check {readiness.evidence_id}, {_long_date(today)}. {readiness.summary} "
            f"Owner: {readiness.owner}, {due}."
        )

    def _log_decision(self, employee_id: str, title: str, decision: Decision, reference: str | None = None) -> None:
        self.evidence.record(
            employee_id=employee_id,
            actor="Rules engine",
            kind="decision",
            title=title,
            detail=decision.reason,
            outcome=decision.outcome,
            rule=decision.rule,
            reference=reference,
        )

    async def _change_ticket(
        self, hire: Hire, title: str, decision: Decision, change: Callable[[], Awaitable[Ticket]]
    ) -> Ticket:
        try:
            ticket = await change()
        except ConnectorError as error:
            self.evidence.record(
                employee_id=hire.employee_id,
                actor=AGENT,
                kind="change",
                title=title,
                detail=f"{error}. The change is not confirmed.",
                outcome="error",
                rule=decision.rule,
            )
            error.logged = True
            raise
        self.evidence.record(
            employee_id=hire.employee_id,
            actor=AGENT,
            kind="change",
            title=title,
            detail=f"{ticket.key} is now {ticket.status}. Owner: {decision.route_to}.",
            outcome="changed",
            rule=decision.rule,
            reference=ticket.key,
        )
        return ticket

    async def reopen_ticket(self, employee_id: str, ticket_key: str, message: str = "") -> ActionResult:
        employee_id = valid_employee_id(employee_id)
        async with self._writes:
            hire, readiness = await self._readiness(employee_id)
            found = await self.tickets.find(employee_id)
            matches = found is not None and found.key.upper() == (ticket_key or "").strip().upper()
            ticket = found if matches else None
            decision = rules.decide_reopen(hire, readiness, ticket)
            self._log_decision(employee_id, "Reopen ticket requested", decision, ticket.key if ticket else None)
            if decision.allowed and ticket:
                comment = self._ticket_comment(hire, readiness, message)
                target = ticket
                ticket = await self._change_ticket(
                    hire, "Ticket reopened", decision, lambda: self.tickets.reopen(target, comment)
                )
            return ActionResult(decision=decision, ticket=ticket)

    async def create_ticket(self, employee_id: str, message: str = "") -> ActionResult:
        employee_id = valid_employee_id(employee_id)
        async with self._writes:
            hire, readiness = await self._readiness(employee_id)
            ticket = await self.tickets.find(employee_id)
            decision = rules.decide_create(readiness, ticket)
            self._log_decision(employee_id, "New ticket requested", decision, ticket.key if ticket else None)
            if decision.allowed:
                summary = f"Set up day-one access for {hire.name} ({employee_id})"
                comment = self._ticket_comment(hire, readiness, message)
                ticket = await self._change_ticket(
                    hire, "Ticket created", decision, lambda: self.tickets.create(employee_id, summary, comment)
                )
            return ActionResult(decision=decision, ticket=ticket)

    async def request_access(self, employee_id: str, entitlement: str) -> ActionResult:
        """Decide an access request. This never grants access; at most it raises a case for the owner."""
        employee_id = valid_employee_id(employee_id)
        names = {name.lower(): name for name in known_entitlements()}
        name = names.get((entitlement or "").strip().lower())
        if name is None:
            raise ValueError(f"Unknown access {entitlement!r}. Choose one of: {', '.join(names.values())}")
        async with self._writes:
            hire = await self.hr.get_hire(employee_id)
            profile, permission = profile_for(hire.job_code), None
            inventory = await self._inventory_or_none(employee_id)
            held = rules.held_access(inventory) if inventory and inventory.complete else None
            if profile and name in profile.after_training:
                training = await self._training_or_none(hire, profile)
                permission = rules.evaluate_permission(name, hire, profile, inventory, training, self.now().date())
            waiting = {r.entitlement for r in self.evidence.reviews(employee_id) if r.outcome != "blocked"}
            decision = rules.decide_access_request(name, profile, permission, held, waiting)
            review = None
            if decision.outcome in {"blocked", "needs_owner", "allowed"} and decision.route_to:
                review = self.evidence.open_review(
                    employee_id=employee_id,
                    entitlement=name,
                    outcome=decision.outcome,
                    rule=decision.rule,
                    owner=decision.route_to,
                    reason=decision.reason,
                )
            self._log_decision(employee_id, f"{name} requested", decision, review.key if review else None)
            return ActionResult(decision=decision, review=review)


__all__ = ["ActionResult", "NotFoundError", "OnboardingService", "Snapshot"]
