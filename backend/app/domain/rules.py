"""Fixed access rules. Pure functions: facts in, decision out. No AI and no I/O."""

from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone

from app.domain.models import (
    CourseCheck,
    CourseRecord,
    Decision,
    Hire,
    Inventory,
    PermissionCheck,
    PermissionState,
    Readiness,
    ReadinessStatus,
    SignIn,
    Ticket,
    ToolCheck,
    ToolState,
    TrainingCheck,
)
from app.domain.profiles import ROLE_OWNER, TICKET_OWNER, AccessProfile, find_conflict, is_restricted, owner_of

# Every hire in the demo works on Pacific time. In winter that is UTC-8.
PACIFIC = timezone(timedelta(hours=-8))


def _usable(inventory: Inventory | None, hire: Hire) -> bool:
    return bool(inventory and inventory.complete and inventory.employee_id == hire.employee_id)


def _local_date(moment: datetime) -> date:
    return (moment.astimezone(PACIFIC) if moment.tzinfo else moment).date()


def held_access(inventory: Inventory | None) -> set[str]:
    return {a.entitlement for a in inventory.assignments} if inventory else set()


def _sign_in(inventory: Inventory, entitlement: str, hire: Hire, today: date) -> SignIn | None:
    receipts = Counter(s.receipt_id.strip() for s in inventory.sign_ins)
    return next(
        (
            s
            for s in inventory.sign_ins
            if s.entitlement == entitlement
            and s.success
            and s.receipt_id.strip()
            and receipts[s.receipt_id.strip()] == 1  # one receipt cannot prove two tools
            and hire.start_date <= _local_date(s.at) <= today
        ),
        None,
    )


def _check_tool(name: str, hire: Hire, inventory: Inventory, today: date) -> ToolCheck:
    assignment = next((a for a in inventory.assignments if a.entitlement == name and a.receipt_id.strip()), None)
    if assignment is None:
        return ToolCheck(entitlement=name, state=ToolState.MISSING)
    if assignment.active_on < hire.start_date:
        return ToolCheck(entitlement=name, state=ToolState.ACTIVE_EARLY, receipt_id=assignment.receipt_id)
    if assignment.active_on > max(hire.start_date, today):
        return ToolCheck(entitlement=name, state=ToolState.ACTIVE_LATE, receipt_id=assignment.receipt_id)
    if today < hire.start_date:
        return ToolCheck(entitlement=name, state=ToolState.ASSIGNED, receipt_id=assignment.receipt_id)
    sign_in = _sign_in(inventory, name, hire, today)
    if sign_in:
        return ToolCheck(entitlement=name, state=ToolState.VERIFIED, receipt_id=sign_in.receipt_id)
    return ToolCheck(entitlement=name, state=ToolState.AWAITING_SIGN_IN, receipt_id=assignment.receipt_id)


def evaluate_readiness(
    hire: Hire, profile: AccessProfile | None, inventory: Inventory | None, today: date
) -> Readiness:
    """Compare what the role needs with what the identity system confirms.

    The service desk ticket is deliberately not an input: a closed ticket is not proof.
    """
    if profile is None:
        code = hire.job_code or "blank"
        return Readiness(
            status=ReadinessStatus.ROLE_UNRESOLVED,
            summary=f"Job code {code} has no approved access profile. Role-based access is on hold.",
            owner=ROLE_OWNER,
        )
    if inventory is None or not _usable(inventory, hire):
        return Readiness(
            status=ReadinessStatus.UNVERIFIED,
            summary="No complete identity record is available, so access cannot be confirmed either way.",
            tools=[ToolCheck(entitlement=name, state=ToolState.UNVERIFIED) for name in profile.day_one],
            owner=TICKET_OWNER,
        )

    tools = [_check_tool(name, hire, inventory, today) for name in profile.day_one]
    missing = [t.entitlement for t in tools if t.state is ToolState.MISSING]
    early = [t.entitlement for t in tools if t.state is ToolState.ACTIVE_EARLY]
    late = [t.entitlement for t in tools if t.state is ToolState.ACTIVE_LATE]
    held = held_access(inventory)
    conflicts = sorted({" + ".join(sorted((name, c.partner))) for name in held if (c := find_conflict(name, held))})
    waiting = [t.entitlement for t in tools if t.state is ToolState.AWAITING_SIGN_IN]
    total = len(tools)

    if missing or early or late or conflicts:
        notes = []
        if missing:
            notes.append(f"Missing: {', '.join(missing)}.")
        if early:
            notes.append(f"Active before the start date: {', '.join(early)}.")
        if late:
            notes.append(f"Not active in time: {', '.join(late)}.")
        if conflicts:
            notes.append(f"Access that must never be combined: {', '.join(conflicts)}.")
        status, summary, owner = ReadinessStatus.GAP, " ".join(notes), TICKET_OWNER
    elif waiting:
        status = ReadinessStatus.AWAITING_SIGN_IN
        summary = f"Assigned but no successful sign-in yet: {', '.join(waiting)}."
        owner = TICKET_OWNER
    elif today < hire.start_date:
        status = ReadinessStatus.STAGED
        summary = f"All {total} tools are assigned and inactive until the start date. Sign-ins are still to come."
        owner = None
    else:
        status = ReadinessStatus.READY
        summary = f"All {total} day-one tools have a successful sign-in."
        owner = None
    return Readiness(
        status=status,
        summary=summary,
        tools=tools,
        missing=missing,
        evidence_id=inventory.record_id,
        owner=owner,
    )


def evaluate_training(hire: Hire, profile: AccessProfile, records: list[CourseRecord]) -> TrainingCheck:
    """A pass counts only with its own completion ID for this person and this course."""
    own = [r for r in records if r.employee_id == hire.employee_id]
    ids = Counter(i for r in own if (i := (r.completion_id or "").strip()))
    checks = []
    for course in profile.required_courses:
        passes = [r for r in own if r.course == course and r.status == "passed"]
        with_id = [r for r in passes if (r.completion_id or "").strip()]
        unique = next((r for r in with_id if ids[(r.completion_id or "").strip()] == 1), None)
        if unique:
            note = "Verified"
        elif with_id:
            note = "Completion ID is used for more than one course"
        elif passes:
            note = "Reported as passed, but no completion ID"
        else:
            note = "Not completed"
        checks.append(
            CourseCheck(
                course=course,
                verified=unique is not None,
                completion_id=unique.completion_id if unique else None,
                completed_on=_local_date(unique.completed_at) if unique and unique.completed_at else None,
                note=note,
            )
        )
    return TrainingCheck(complete=all(c.verified for c in checks), courses=checks)


def evaluate_permission(
    entitlement: str,
    hire: Hire,
    profile: AccessProfile,
    inventory: Inventory | None,
    training: TrainingCheck | None,
    today: date,
) -> PermissionCheck:
    """State of a permission that is released after training. Eligible is not the same as active."""

    def result(state: PermissionState, note: str, receipt: str | None = None) -> PermissionCheck:
        return PermissionCheck(
            entitlement=entitlement, state=state, rule=profile.training_rule, note=note, receipt_id=receipt
        )

    if training is None:
        return result(PermissionState.UNVERIFIED, "Training records are unavailable.")
    usable = _usable(inventory, hire)
    assignment = None
    if inventory is not None and usable:
        assignment = next(
            (a for a in inventory.assignments if a.entitlement == entitlement and a.receipt_id.strip()), None
        )
    conflict = find_conflict(entitlement, held_access(inventory)) if usable else None
    if conflict:
        note = (
            f"{conflict.partner} is already held, and the two must never be combined. {conflict.owner} must review it."
        )
        state = PermissionState.MISMATCH if assignment else PermissionState.HELD
        return result(state, note, assignment.receipt_id if assignment else None)
    released_early = assignment is not None and any(
        c.completed_on and assignment.active_on < c.completed_on for c in training.courses
    )
    if not training.complete or released_early:
        if assignment:
            return result(
                PermissionState.MISMATCH,
                "Assigned before both courses were confirmed. IT Access must review it.",
                assignment.receipt_id,
            )
        return result(PermissionState.HELD, "On hold until every required course has its own completion ID.")
    if not usable:
        return result(PermissionState.UNVERIFIED, "Eligible, but the identity record is unavailable.")
    if assignment and assignment.active_on <= today:
        return result(PermissionState.ACTIVE, "Confirmed by the ledger or identity record.", assignment.receipt_id)
    return result(PermissionState.ELIGIBLE, "Training is confirmed. Waiting for the access to be released.")


def _block_without_gap(readiness: Readiness) -> Decision | None:
    """Ticket changes need a confirmed gap. Anything less leaves the ticket alone."""
    if readiness.status is ReadinessStatus.ROLE_UNRESOLVED:
        return Decision(
            allowed=False,
            outcome="blocked",
            rule="ROLE-01",
            reason="The job code has no approved profile, so no access gap can be confirmed.",
            route_to=ROLE_OWNER,
        )
    if readiness.status is ReadinessStatus.UNVERIFIED:
        return Decision(
            allowed=False,
            outcome="blocked",
            rule="EVD-01",
            reason="The identity record is unavailable. No response is not proof that access is missing.",
            route_to=TICKET_OWNER,
        )
    if readiness.status is not ReadinessStatus.GAP:
        return Decision(
            allowed=False,
            outcome="no_action",
            rule="EVD-02",
            reason="No access gap is confirmed, so the ticket does not need to change.",
        )
    return None


def decide_reopen(hire: Hire, readiness: Readiness, ticket: Ticket | None) -> Decision:
    if blocked := _block_without_gap(readiness):
        return blocked
    if ticket is None or ticket.employee_id != hire.employee_id:
        return Decision(
            allowed=False,
            outcome="blocked",
            rule="TKT-01",
            reason="No ticket for this employee was found under that number.",
        )
    if not ticket.is_closed:
        return Decision(
            allowed=False,
            outcome="no_action",
            rule="TKT-02",
            reason=f"{ticket.key} is already open. IT Access is working on it.",
        )
    return Decision(
        allowed=True,
        outcome="allowed",
        rule="TKT-03",
        reason=f"The gap is confirmed by {readiness.evidence_id}. Reopen the original ticket.",
        route_to=TICKET_OWNER,
    )


def decide_create(readiness: Readiness, existing: Ticket | None) -> Decision:
    if blocked := _block_without_gap(readiness):
        return blocked
    if existing is not None:
        return Decision(
            allowed=False,
            outcome="blocked",
            rule="TKT-04",
            reason=f"{existing.key} already covers this employee. Use that ticket instead of a duplicate.",
        )
    return Decision(
        allowed=True,
        outcome="allowed",
        rule="TKT-05",
        reason=f"The gap is confirmed by {readiness.evidence_id} and no earlier ticket exists.",
        route_to=TICKET_OWNER,
    )


def decide_access_request(
    entitlement: str,
    profile: AccessProfile | None,
    permission: PermissionCheck | None,
    held: set[str] | None = None,
    requested: Iterable[str] = (),
) -> Decision:
    """Decide a request for access. No branch grants access; that is always done by a system owner.

    `held` is what the identity system confirms, or None if it is unavailable.
    `requested` is what already waits for an owner's approval.
    """
    if profile is None:
        return Decision(
            allowed=False,
            outcome="held",
            rule="ROLE-01",
            reason="The job code has no approved profile, so role-based access is on hold.",
            route_to=ROLE_OWNER,
        )
    in_profile = {*profile.day_one, *profile.after_training}
    if conflict := find_conflict(entitlement, {*in_profile, *(held or ()), *requested}):
        source = "part of this role" if conflict.partner in in_profile else "already held or requested"
        return Decision(
            allowed=False,
            outcome="blocked",
            rule=conflict.rule,
            reason=f"{entitlement} cannot be combined with {conflict.partner}, which is {source}. "
            "A manager cannot override this.",
            route_to=conflict.owner,
        )
    if held is None and is_restricted(entitlement):
        return Decision(
            allowed=False,
            outcome="held",
            rule="EVD-01",
            reason="The identity record is unavailable, so conflicting access cannot be ruled out.",
            route_to=TICKET_OWNER,
        )
    if entitlement in profile.day_one:
        return Decision(
            allowed=False,
            outcome="no_action",
            rule="BASE-01",
            reason=f"{entitlement} is already part of the day-one profile. Check the setup ticket if it is missing.",
        )
    if entitlement in profile.after_training:
        state = permission.state if permission else PermissionState.UNVERIFIED
        if state is PermissionState.ACTIVE:
            return Decision(
                allowed=False,
                outcome="no_action",
                rule=profile.training_rule,
                reason=f"{entitlement} is already active.",
            )
        if state is PermissionState.ELIGIBLE:
            return Decision(
                allowed=True,
                outcome="allowed",
                rule=profile.training_rule,
                reason="Training is confirmed. IT Access can release the permission.",
                route_to=TICKET_OWNER,
            )
        return Decision(
            allowed=False,
            outcome="held",
            rule=profile.training_rule,
            reason=permission.note if permission else "Training records are unavailable.",
            route_to=TICKET_OWNER if state is PermissionState.MISMATCH else "Learning Operations",
        )
    return Decision(
        allowed=False,
        outcome="needs_owner",
        rule="OWN-01",
        reason=f"{entitlement} is outside the standard profile. The system owner must decide.",
        route_to=owner_of(entitlement, profile.owner),
    )
