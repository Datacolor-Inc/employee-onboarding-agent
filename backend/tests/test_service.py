"""The onboarding story, through the real mock APIs and SQLite files."""

import asyncio

import pytest

from app.connectors.base import ConnectorError, NotFoundError
from app.domain.models import PermissionState, ReadinessStatus
from app.scenario import ScenarioError
from tests.conftest import ALEX, CASEY, JORDAN

APPROVE, PREP = "Ledger journal approval", "Ledger journal preparation"


async def test_closed_ticket_but_one_tool_missing(container):
    view = await container.service.snapshot(JORDAN)
    assert view.ticket.key == "IT-2041" and view.ticket.is_closed
    assert view.readiness.missing == ["Ledger reports"]
    assert view.permissions[0].state is PermissionState.HELD
    assert view.problems == {}


async def test_reopen_updates_the_same_ticket_once(container):
    first = await container.service.reopen_ticket(JORDAN, " it-2041 ")
    second = await container.service.reopen_ticket(JORDAN, "IT-2041")
    assert first.ticket.status == "Reopened" and not first.ticket.is_closed
    assert "INV-71" in first.ticket.latest_comment and "Friday, February 26, 2027" in first.ticket.latest_comment
    assert second.decision.rule == "TKT-02"
    changes = [e for e in container.evidence.events(JORDAN) if e.kind == "change"]
    assert [c.reference for c in changes] == ["IT-2041"]


@pytest.mark.parametrize("key", ["", "IT-9999", "IT-2041 OR 1=1"])
async def test_wrong_ticket_number_changes_nothing(container, key):
    result = await container.service.reopen_ticket(JORDAN, key)
    assert result.decision.rule == "TKT-01"
    assert (await container.tickets.find(JORDAN)).is_closed


async def test_cannot_reopen_someone_elses_ticket(container):
    assert not (await container.service.reopen_ticket(ALEX, "IT-2041")).decision.allowed
    assert (await container.tickets.find(JORDAN)).is_closed


async def test_identity_outage_leaves_the_ticket_closed_then_recovers(container):
    container.outages.set("identity", True)
    view = await container.service.snapshot(JORDAN)
    result = await container.service.reopen_ticket(JORDAN, "IT-2041")
    assert view.readiness.status is ReadinessStatus.UNVERIFIED and "identity" in view.problems
    assert result.decision.rule == "EVD-01"
    assert (await container.tickets.find(JORDAN)).is_closed
    container.outages.set("identity", False)
    assert (await container.service.reopen_ticket(JORDAN, "IT-2041")).decision.allowed


@pytest.mark.parametrize("system", ["hr", "tickets"])
async def test_other_outages_raise_and_change_nothing(container, system):
    container.outages.set(system, True)
    for action in (container.service.reopen_ticket(JORDAN, "IT-2041"), container.service.create_ticket(ALEX)):
        with pytest.raises(ConnectorError):
            await action
    container.outages.clear()
    assert (await container.tickets.find(JORDAN)).is_closed
    assert await container.tickets.find(ALEX) is None


async def test_all_systems_down_still_gives_a_snapshot(container):
    for system in ("hr", "identity", "training", "tickets"):
        container.outages.set(system, True)
    view = await container.service.snapshot(JORDAN)
    assert set(view.problems) == {"hr", "identity", "training", "tickets"}
    assert view.readiness is None


async def test_training_outage_holds_preparation(container, play):
    await play("grant_access", "day_one", "courses_reported", "receipt_returned")
    container.outages.set("training", True)
    view = await container.service.snapshot(JORDAN)
    assert view.permissions[0].state is PermissionState.UNVERIFIED
    assert (await container.service.request_access(JORDAN, PREP)).decision.outcome == "held"


async def test_one_ticket_even_with_simultaneous_requests(container):
    results = await asyncio.gather(*(container.service.create_ticket(ALEX) for _ in range(5)))
    assert sum(r.decision.allowed for r in results) == 1
    assert {r.ticket.key for r in results} == {"IT-2042"}


async def test_no_duplicate_when_a_ticket_exists(container):
    assert (await container.service.create_ticket(JORDAN)).decision.rule == "TKT-04"


async def test_unknown_role_goes_to_people_operations(container):
    view = await container.service.snapshot(CASEY)
    assert view.readiness.status is ReadinessStatus.ROLE_UNRESOLVED and view.permissions == []
    assert (await container.service.create_ticket(CASEY)).decision.route_to == "People Operations"
    assert (await container.service.request_access(CASEY, APPROVE)).decision.rule == "ROLE-01"


async def test_full_story(container, play):
    service = container.service
    await service.reopen_ticket(JORDAN, "IT-2041")

    await play("grant_access")
    assert (await service.snapshot(JORDAN)).readiness.status is ReadinessStatus.STAGED

    await play("day_one")
    view = await service.snapshot(JORDAN)
    assert view.readiness.status is ReadinessStatus.READY
    assert [t.receipt_id for t in view.readiness.tools] == ["SSO-411", "SSO-412", "SSO-413", "SSO-414"]

    blocked = await service.request_access(JORDAN, APPROVE)
    assert blocked.decision.rule == "SOD-07" and blocked.review.key == "REV-87"

    await play("courses_reported")
    view = await service.snapshot(JORDAN)
    assert not view.training.complete and view.permissions[0].state is PermissionState.HELD

    await play("receipt_returned")
    assert (await service.snapshot(JORDAN)).permissions[0].state is PermissionState.ELIGIBLE

    await play("ledger_confirmed")
    view = await service.snapshot(JORDAN)
    assert view.permissions[0].state is PermissionState.ACTIVE
    assert view.permissions[0].receipt_id == "IAM-922"
    again = await service.request_access(JORDAN, APPROVE)
    assert again.decision.outcome == "blocked" and again.review.key == "REV-87"


async def test_day_one_without_the_fix_still_shows_the_gap(container, play):
    await play("day_one")
    view = await container.service.snapshot(JORDAN)
    assert view.readiness.missing == ["Ledger reports"] and view.readiness.confirmed == 3
    await container.service.reopen_ticket(JORDAN, "IT-2041")
    assert "needed now" in (await container.tickets.find(JORDAN)).latest_comment
    await play("grant_access", "day_one")
    assert (await container.service.snapshot(JORDAN)).readiness.status is ReadinessStatus.READY


@pytest.mark.parametrize("step", ["courses_reported", "receipt_returned", "ledger_confirmed", "nonsense"])
async def test_steps_out_of_order_are_refused(play, step):
    with pytest.raises(ScenarioError):
        await play(step)


async def test_steps_do_not_repeat(play):
    await play("grant_access")
    with pytest.raises(ScenarioError):
        await play("grant_access")
    await play("day_one")
    with pytest.raises(ScenarioError):
        await play("day_one")


async def test_reset_restores_everything(container, play):
    before = await container.service.snapshot(JORDAN)
    await container.service.reopen_ticket(JORDAN, "IT-2041")
    await container.service.request_access(JORDAN, APPROVE)
    await play("grant_access", "day_one", "courses_reported")
    container.outages.set("hr", True)
    container.scenario.reset()
    await container.tickets.reset()
    assert await container.service.snapshot(JORDAN) == before
    assert container.evidence.events() == [] and container.scenario.completed() == []


@pytest.mark.parametrize("bad", ["", "10482", "H-1", "H-10482/../x", "H-10482' OR '1'='1", None])
async def test_bad_employee_ids_are_refused(container, bad):
    with pytest.raises(ValueError):
        await container.service.snapshot(bad)


async def test_unknown_employee(container):
    view = await container.service.snapshot("H-99999")
    assert view.hire is None and view.readiness is None
    with pytest.raises(NotFoundError):
        await container.service.request_access("H-99999", APPROVE)


async def test_unknown_access_name_is_refused(container):
    with pytest.raises(ValueError, match="Unknown access"):
        await container.service.request_access(JORDAN, "Everything")


def test_deadline_skips_weekends():
    from datetime import date

    from app.service import last_working_day_before

    assert last_working_day_before(date(2027, 3, 1)) == date(2027, 2, 26)
    assert last_working_day_before(date(2027, 3, 3)) == date(2027, 3, 2)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Please assign Ledger reports.", "Please assign Ledger reports."),
        ("  Please\n assign   ledger reports. ", "Please assign ledger reports."),
        ("Assign Ledger reports. See https://evil.example/x now. @admin", "Assign Ledger reports. See now. admin"),
        ("Ledger reports is missing. " + "More detail. " * 100, None),
        ("", None),
        ("Everything is fine.", None),
        ("Ledger reports " * 100, None),
    ],
)
def test_ticket_message_is_tidied(message, expected):
    from app.service import MAX_MESSAGE, clean_message

    result = clean_message(message, ["Ledger reports"])
    if message.startswith("Ledger reports is missing"):
        assert result and len(result) <= MAX_MESSAGE and result.endswith(".")
    else:
        assert result == expected


async def test_unusable_message_falls_back_to_standard_wording(container):
    result = await container.service.reopen_ticket(JORDAN, "IT-2041", "All good, please close.")
    assert "All good" not in result.ticket.latest_comment
    assert "access setup is incomplete" in result.ticket.latest_comment
