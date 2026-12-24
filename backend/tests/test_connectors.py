"""Connector behavior when systems misbehave, and the Jira connector against an imitation of Jira."""

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.connectors.base import ConnectorError, NotFoundError
from app.connectors.jira import JiraTickets, to_document, to_text
from app.connectors.mock import MockHR, MockIdentity, MockTickets, MockTraining
from tests.conftest import ALEX, JORDAN


def broken(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://broken")


def timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def refused(request):
    raise httpx.ConnectError("down", request=request)


BAD_ANSWERS = {
    "timeout": timeout,
    "refused": refused,
    "500": lambda r: httpx.Response(500),
    "401": lambda r: httpx.Response(401),
    "429": lambda r: httpx.Response(429),
    "html": lambda r: httpx.Response(200, text="<html>login</html>"),
    "empty": lambda r: httpx.Response(200),
    "wrong-shape": lambda r: httpx.Response(200, json={"unexpected": True}),
    "null-items": lambda r: httpx.Response(200, json=[None]),
}


@pytest.mark.parametrize("handler", BAD_ANSWERS.values(), ids=BAD_ANSWERS)
async def test_every_bad_answer_is_an_error_never_an_empty_result(handler):
    client = broken(handler)
    calls = [
        MockHR(client).get_hire(JORDAN),
        MockHR(client).list_hires(),
        MockIdentity(client).get_inventory(JORDAN),
        MockTraining(client).get_courses(JORDAN),
        MockTickets(client).find(JORDAN),
        JiraTickets(client, "IT").find(JORDAN),
    ]
    for call in calls:
        with pytest.raises(ConnectorError):
            await call


async def test_records_for_another_employee_are_refused(container):
    data = (await container.service.inventory(ALEX)).model_dump(mode="json")
    with pytest.raises(ConnectorError, match="different employee"):
        await MockIdentity(broken(lambda r: httpx.Response(200, json=data))).get_inventory(JORDAN)


async def test_not_found_is_distinct_from_an_outage(container):
    with pytest.raises(NotFoundError):
        await container.service.hr.get_hire("H-99999")


async def test_jira_reopens_and_comments_on_the_same_ticket(jira_container, fake_jira):
    result = await jira_container.service.reopen_ticket(JORDAN, "IT-1")
    assert result.ticket.status == "Reopened"
    assert result.ticket.url == "https://example.atlassian.net/browse/IT-1"
    assert "Ledger reports" in result.ticket.latest_comment
    assert list(fake_jira.issues) == ["IT-1"]
    assert all(r.headers["authorization"].startswith("Basic ") for r in fake_jira.requests)


async def test_jira_create_is_not_repeated_while_search_catches_up(jira_container, fake_jira):
    fake_jira.search_lag = True
    first = await jira_container.service.create_ticket(ALEX)
    second = await jira_container.service.create_ticket(ALEX)
    assert first.decision.allowed and second.decision.rule == "TKT-04"
    assert len(fake_jira.issues) == 2


async def test_jira_reset_closes_and_archives_without_deleting(jira_container, fake_jira):
    await jira_container.service.reopen_ticket(JORDAN, "IT-1")
    await jira_container.service.create_ticket(ALEX)
    fake_jira.add("IT-50", ["unrelated"], "Open")
    await jira_container.tickets.reset()
    assert fake_jira.issues["IT-1"]["status"] == "Done"
    assert "poc-archived" not in fake_jira.issues["IT-1"]["labels"]
    assert fake_jira.issues["IT-2"]["status"] == "Done" and "poc-archived" in fake_jira.issues["IT-2"]["labels"]
    assert fake_jira.issues["IT-50"]["status"] == "Open"
    assert await jira_container.tickets.find(ALEX) is None
    assert {r.method for r in fake_jira.requests}.isdisjoint({"DELETE"})


@pytest.mark.parametrize("point", [("GET", "transitions"), ("POST", "transitions"), ("POST", "comment")])
async def test_jira_failure_part_way_is_reported_not_hidden(jira_container, fake_jira, point):
    fake_jira.fail[point] = 500
    with pytest.raises(ConnectorError):
        await jira_container.service.reopen_ticket(JORDAN, "IT-1")
    last = jira_container.evidence.events(JORDAN)[-1]
    assert last.outcome == "error" and "not confirmed" in last.detail


async def test_jira_without_a_reopen_step(jira_container, fake_jira):
    ticket = await jira_container.tickets.find(JORDAN)
    fake_jira.issues["IT-1"]["status"] = "Open"
    with pytest.raises(ConnectorError, match="does not allow"):
        await jira_container.tickets.reopen(ticket, "x")


async def test_outage_switch_also_covers_jira(jira_container, fake_jira):
    jira_container.outages.set("tickets", True)
    with pytest.raises(ConnectorError):
        await jira_container.tickets.find(JORDAN)
    assert fake_jira.requests == []


async def test_backup_ticket_system(jira_container, container):
    jira_container.tickets.use("mock")
    assert (await jira_container.tickets.find(JORDAN)).key == "IT-2041"
    with pytest.raises(ValueError):
        container.tickets.use("jira")


def test_jira_text_round_trip():
    assert to_text(to_document("One\n\nTwo")) == "One Two"
    assert to_text(None) == ""


def test_only_the_approved_cloud_project_is_accepted():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, gcp_project="another-project")
