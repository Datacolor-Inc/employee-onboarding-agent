"""The access rules on their own. No systems, no AI."""

from datetime import date, datetime

import pytest

from app.domain import rules
from app.domain.models import (
    Assignment,
    CourseRecord,
    Hire,
    Inventory,
    PermissionCheck,
    ReadinessStatus,
    SignIn,
    Ticket,
    ToolState,
)
from app.domain.models import PermissionState as P
from app.domain.profiles import ENGINEERING, FINANCE, known_entitlements, profile_for

FRIDAY, START, LATER = date(2027, 2, 26), date(2027, 3, 1), date(2027, 3, 8)
PREP, APPROVE = "Ledger journal preparation", "Ledger journal approval"
FIRST, SECOND = FINANCE.required_courses


def hire(**changes) -> Hire:
    base = dict(
        employee_id="H-10482", name="Jordan Lee", job_code="FIN-RA2", job_title="Revenue Accountant II",
        department="Finance", level="II", manager="Dana Brooks", start_date=START, work_state="CA",
        work_mode="Hybrid", employee_type="Regular",
    )  # fmt: skip
    return Hire(**base | changes)


def assign(name, active_on=START, receipt="IAM-1"):
    return Assignment(entitlement=name, receipt_id=receipt, active_on=active_on)


def sign_in(name, day=START, success=True, receipt=None):
    receipt = f"SSO-{name}" if receipt is None else receipt
    return SignIn(entitlement=name, receipt_id=receipt, at=datetime(day.year, day.month, day.day, 9), success=success)


def inventory(assignments=(), sign_ins=(), **changes) -> Inventory:
    base = dict(employee_id="H-10482", record_id="INV-71", checked_at=datetime(2027, 2, 26, 8, 45), complete=True)
    return Inventory(**base | changes, assignments=list(assignments), sign_ins=list(sign_ins))


ALL = [assign(n) for n in FINANCE.day_one]
THREE = ALL[:3]


def course(name, completion_id, status="passed", employee_id="H-10482", when=datetime(2027, 3, 4)):
    return CourseRecord(
        employee_id=employee_id, course=name, due=date(2027, 3, 5), status=status, completion_id=completion_id,
        completed_at=when,
    )  # fmt: skip


def ready(inv, today=FRIDAY, profile=FINANCE, person=None):
    return rules.evaluate_readiness(person or hire(), profile, inv, today)


class TestReadiness:
    def test_missing_tool_is_a_gap(self):
        result = ready(inventory(THREE))
        assert result.status is ReadinessStatus.GAP
        assert result.missing == ["Ledger reports"]
        assert (result.confirmed, len(result.tools)) == (3, 4)
        assert result.evidence_id == "INV-71"

    def test_nothing_assigned_is_a_gap_for_every_tool(self):
        assert ready(inventory()).missing == list(FINANCE.day_one)

    @pytest.mark.parametrize("record", [None, inventory(THREE, complete=False), inventory(ALL, employee_id="H-99999")])
    def test_no_usable_record_is_unverified_not_missing(self, record):
        result = ready(record)
        assert result.status is ReadinessStatus.UNVERIFIED
        assert result.missing == [] and result.confirmed == 0

    def test_everything_assigned_before_start_is_staged_not_ready(self):
        result = ready(inventory(ALL))
        assert result.status is ReadinessStatus.STAGED
        assert {t.state for t in result.tools} == {ToolState.ASSIGNED}

    def test_sign_in_before_start_does_not_count(self):
        early = [sign_in(n, FRIDAY) for n in FINANCE.day_one]
        assert ready(inventory(ALL, early)).status is ReadinessStatus.STAGED
        assert ready(inventory(ALL, early), START).status is ReadinessStatus.AWAITING_SIGN_IN

    def test_access_active_before_start_is_flagged(self):
        result = ready(inventory([*THREE, assign("Ledger reports", FRIDAY)]))
        assert result.status is ReadinessStatus.GAP
        assert "Active before the start date: Ledger reports" in result.summary

    def test_every_tool_needs_its_own_sign_in(self):
        signed = [sign_in(n) for n in FINANCE.day_one]
        assert ready(inventory(ALL, signed[:3]), START).status is ReadinessStatus.AWAITING_SIGN_IN
        assert ready(inventory(ALL, signed), START).status is ReadinessStatus.READY

    @pytest.mark.parametrize(
        "bad",
        [
            sign_in("Ledger reports", success=False),
            sign_in("Ledger reports", receipt=" "),
            sign_in("Ledger reports", day=LATER),
            sign_in("Something else"),
        ],
    )
    def test_bad_sign_ins_do_not_count(self, bad):
        signed = [sign_in(n) for n in FINANCE.day_one[:3]]
        assert ready(inventory(ALL, [*signed, bad]), START).status is ReadinessStatus.AWAITING_SIGN_IN

    def test_sign_in_without_assignment_is_still_missing(self):
        signed = [sign_in(n) for n in FINANCE.day_one]
        assert ready(inventory(THREE, signed), START).missing == ["Ledger reports"]

    def test_assignment_without_a_receipt_is_missing(self):
        assert ready(inventory([*THREE, assign("Ledger reports", receipt=" ")])).missing == ["Ledger reports"]

    def test_unknown_role_is_never_guessed(self):
        result = ready(inventory(ALL), profile=None, person=hire(job_code="OPS-X9"))
        assert result.status is ReadinessStatus.ROLE_UNRESOLVED
        assert result.owner == "People Operations" and result.tools == []


@pytest.mark.parametrize("code", ["", " ", None, "UNMAPPED", "fin-ra2", "Finance"])
def test_only_exact_job_codes_have_a_profile(code):
    assert profile_for(code) is None


class TestTraining:
    def check(self, *records):
        return rules.evaluate_training(hire(), FINANCE, list(records))

    def test_two_passes_with_their_own_ids(self):
        assert self.check(course(FIRST, "LMS-380"), course(SECOND, "LMS-381")).complete

    @pytest.mark.parametrize(
        "records",
        [
            [],
            [course(FIRST, "LMS-380")],
            [course(FIRST, "LMS-380"), course(SECOND, None)],
            [course(FIRST, None), course(SECOND, "LMS-381")],
            [course(FIRST, "LMS-380"), course(SECOND, "  ")],
            [course(FIRST, "LMS-380"), course(SECOND, "LMS-380")],
            [course(FIRST, "LMS-380"), course(SECOND, " LMS-380 ")],
            [course(FIRST, "LMS-380"), course(SECOND, "LMS-381", status="in_progress")],
            [course(FIRST, "LMS-380"), course(SECOND, "LMS-381", employee_id="H-99999")],
            [course(FIRST, "LMS-380"), course("Data privacy", "LMS-381")],
        ],
        ids=["none", "one", "no-id", "no-id-reversed", "blank-id", "same-id", "same-id-spaces", "unfinished",
             "other-person", "other-course"],
    )  # fmt: skip
    def test_anything_less_is_incomplete(self, records):
        assert not self.check(*records).complete

    def test_pass_without_id_is_explained(self):
        assert "no completion ID" in self.check(course(FIRST, "LMS-380"), course(SECOND, None)).courses[1].note


class TestPermission:
    done = [course(FIRST, "LMS-380"), course(SECOND, "LMS-381")]

    def check(self, records, inv, today=LATER):
        training = None if records is None else rules.evaluate_training(hire(), FINANCE, records)
        return rules.evaluate_permission(PREP, hire(), FINANCE, inv, training, today).state

    def test_states(self):
        active = inventory([*ALL, assign(PREP, LATER)])
        assert self.check([], inventory(ALL)) is P.HELD
        assert self.check(self.done, inventory(ALL)) is P.ELIGIBLE
        assert self.check(self.done, active) is P.ACTIVE
        assert self.check(self.done, active, today=date(2027, 3, 5)) is P.ELIGIBLE
        assert self.check(self.done, None) is P.UNVERIFIED
        assert self.check(None, active) is P.UNVERIFIED

    def test_access_released_before_proof_is_a_mismatch(self):
        assert self.check(self.done[:1], inventory([assign(PREP, LATER)])) is P.MISMATCH
        assert self.check(self.done, inventory([assign(PREP, START)])) is P.MISMATCH


class TestTicketRules:
    closed = Ticket(key="IT-1", employee_id="H-10482", summary="s", status="Done", is_closed=True)

    def test_reopen_only_with_a_confirmed_gap_and_own_closed_ticket(self):
        gap = ready(inventory(THREE))
        assert rules.decide_reopen(hire(), gap, self.closed).allowed
        assert rules.decide_reopen(hire(), gap, None).rule == "TKT-01"
        other = self.closed.model_copy(update={"employee_id": "H-10495"})
        assert not rules.decide_reopen(hire(), gap, other).allowed
        already_open = self.closed.model_copy(update={"is_closed": False})
        assert rules.decide_reopen(hire(), gap, already_open).outcome == "no_action"

    @pytest.mark.parametrize(
        ("result", "rule"),
        [
            (ready(None), "EVD-01"),
            (ready(inventory(ALL)), "EVD-02"),
            (ready(inventory(ALL), profile=None), "ROLE-01"),
        ],
    )
    def test_no_confirmed_gap_means_no_ticket_change(self, result, rule):
        for decision in (rules.decide_reopen(hire(), result, self.closed), rules.decide_create(result, None)):
            assert not decision.allowed and decision.rule == rule

    def test_never_create_a_duplicate(self):
        gap = ready(inventory(THREE))
        assert rules.decide_create(gap, None).allowed
        assert rules.decide_create(gap, self.closed).rule == "TKT-04"


class TestAccessRequests:
    def permission(self, state):
        return PermissionCheck(entitlement=PREP, state=state, rule="TRN-04", note="n")

    @pytest.mark.parametrize("state", list(P))
    def test_approval_is_blocked_whatever_the_training_state(self, state):
        decision = rules.decide_access_request(APPROVE, FINANCE, self.permission(state), set())
        assert (decision.outcome, decision.rule) == ("blocked", "SOD-07")
        assert decision.route_to == "Ledger system owner"

    @pytest.mark.parametrize(
        ("state", "outcome"),
        [(P.HELD, "held"), (P.UNVERIFIED, "held"), (P.MISMATCH, "held"), (P.ELIGIBLE, "allowed"),
         (P.ACTIVE, "no_action")],
    )  # fmt: skip
    def test_preparation_follows_training(self, state, outcome):
        assert rules.decide_access_request(PREP, FINANCE, self.permission(state), set()).outcome == outcome

    def test_missing_permission_facts_are_held(self):
        assert rules.decide_access_request(PREP, FINANCE, None, set()).outcome == "held"

    def test_other_requests(self):
        assert rules.decide_access_request("Bank portal", FINANCE, None).outcome == "needs_owner"
        assert rules.decide_access_request("Vendor payment", FINANCE, None, set()).outcome == "needs_owner"
        assert rules.decide_access_request("Email", FINANCE, None).outcome == "no_action"
        assert rules.decide_access_request("Solo release", ENGINEERING, None).rule == "SOD-11"
        assert rules.decide_access_request(APPROVE, None, None).rule == "ROLE-01"

    def test_only_an_eligible_after_training_permission_is_ever_allowed(self):
        for profile in (FINANCE, ENGINEERING):
            for name in known_entitlements():
                for state in P:
                    if rules.decide_access_request(name, profile, self.permission(state), set()).allowed:
                        assert name in profile.after_training and state is P.ELIGIBLE
