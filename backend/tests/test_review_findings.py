"""Regression tests for the problems found in the independent review."""

import asyncio
import time
from datetime import UTC, date, datetime

import httpx
import pytest

from app.agent.citations import check_citations
from app.agent.runner import Agent, BusyError
from app.api import chat
from app.connectors import jira as jira_module
from app.connectors.base import ConnectorError
from app.domain import rules
from app.domain.models import PermissionState, ReadinessStatus
from app.domain.profiles import ENGINEERING, FINANCE
from app.knowledge.chunker import load_chunks
from app.knowledge.index import KnowledgeIndex
from tests.conftest import ALEX, JORDAN
from tests.fake_llm import ScriptedModel, call
from tests.test_rules import ALL, APPROVE, FIRST, LATER, PREP, SECOND, START, assign, course, hire, inventory, sign_in

DONE = [course(FIRST, "LMS-380"), course(SECOND, "LMS-381")]


def grant(container, employee, name):
    with container.database.connect("identity") as db:
        db.execute("INSERT INTO assignments VALUES (?, ?, 'IAM-999', '2027-03-01')", (employee, name))


# Nobody may hold both halves of a forbidden pair


async def test_held_approval_blocks_preparation(container, play):
    await play("grant_access", "day_one", "courses_reported", "receipt_returned")
    grant(container, JORDAN, APPROVE)
    result = await container.service.request_access(JORDAN, PREP)
    assert (result.decision.outcome, result.decision.rule) == ("blocked", "SOD-07")
    view = await container.service.snapshot(JORDAN)
    assert view.permissions[0].state is PermissionState.HELD and "never be combined" in view.permissions[0].note


def test_both_halves_held_is_never_shown_as_fine():
    signed = [sign_in(n) for n in FINANCE.day_one]
    both = inventory([*ALL, assign(PREP, LATER), assign(APPROVE)], signed)
    readiness = rules.evaluate_readiness(hire(), FINANCE, both, LATER)
    assert readiness.status is ReadinessStatus.GAP and APPROVE in readiness.summary
    training = rules.evaluate_training(hire(), FINANCE, DONE)
    check = rules.evaluate_permission(PREP, hire(), FINANCE, both, training, LATER)
    assert check.state is PermissionState.MISMATCH


@pytest.mark.parametrize(
    ("employee", "first", "second", "rule"),
    [
        (JORDAN, "Vendor creation", "Vendor payment", "SOD-07"),
        (JORDAN, "Vendor payment", "Vendor creation", "SOD-07"),
        (ALEX, PREP, APPROVE, "SOD-07"),
        (ALEX, APPROVE, PREP, "SOD-07"),
    ],
)
async def test_second_half_is_blocked_once_the_first_is_requested(container, employee, first, second, rule):
    one = await container.service.request_access(employee, first)
    two = await container.service.request_access(employee, second)
    assert one.decision.outcome == "needs_owner" and one.decision.route_to == "Ledger system owner"
    assert (two.decision.outcome, two.decision.rule) == ("blocked", rule)


def test_conflicts_cannot_be_ruled_out_during_an_outage():
    assert rules.decide_access_request("Vendor payment", FINANCE, None, None).rule == "EVD-01"
    assert rules.decide_access_request(APPROVE, FINANCE, None, None).rule == "SOD-07"
    assert rules.decide_access_request("Bank portal", FINANCE, None, None).outcome == "needs_owner"
    assert rules.decide_access_request("Solo release", ENGINEERING, None, None).rule == "SOD-11"


# Dates and receipts


def test_access_that_starts_too_late_is_a_gap():
    late = inventory([*ALL[:3], assign("Ledger reports", date(2027, 3, 15))])
    for today in (date(2027, 2, 26), START, date(2027, 3, 14)):
        result = rules.evaluate_readiness(hire(), FINANCE, late, today)
        assert result.status is ReadinessStatus.GAP and result.confirmed == 3
    late_signed = late.model_copy(update={"sign_ins": [sign_in(n, date(2027, 3, 15)) for n in FINANCE.day_one]})
    assert rules.evaluate_readiness(hire(), FINANCE, late_signed, date(2027, 3, 15)).status is ReadinessStatus.READY


def test_sign_in_dates_use_local_time():
    signs = [sign_in(n) for n in FINANCE.day_one]
    signs[0].at = datetime(2027, 3, 1, 2, 0, tzinfo=UTC)  # still February 28 in California
    result = rules.evaluate_readiness(hire(), FINANCE, inventory(ALL, signs), START)
    assert result.status is ReadinessStatus.AWAITING_SIGN_IN


def test_one_receipt_cannot_prove_two_tools():
    signs = [sign_in(n, receipt="SSO-1") for n in FINANCE.day_one]
    result = rules.evaluate_readiness(hire(), FINANCE, inventory(ALL, signs), START)
    assert result.status is ReadinessStatus.AWAITING_SIGN_IN


# Jira


@pytest.mark.parametrize("answer", [{"key": "IT-1", "fields": {}}, {"key": "IT-1", "fields": {"labels": None}}, None])
async def test_incomplete_ticket_never_leads_to_a_duplicate(jira_container, fake_jira, monkeypatch, answer):
    monkeypatch.setattr(fake_jira, "_issue", lambda key: answer)
    with pytest.raises(ConnectorError):
        await jira_container.service.create_ticket(JORDAN)
    assert list(fake_jira.issues) == ["IT-1"]


async def test_lost_create_answer_is_not_repeated(jira_container, fake_jira, monkeypatch):
    fake_jira.search_lag = True
    original = fake_jira.handle

    def lose_answer(request):
        response = original(request)
        if request.method == "POST" and request.url.path.endswith("/issue"):
            raise httpx.ReadTimeout("lost", request=request)
        return response

    connector = jira_container.tickets._connectors["jira"]
    connector._client = httpx.AsyncClient(transport=httpx.MockTransport(lose_answer), base_url="https://x.test")
    for _ in range(3):
        with pytest.raises(ConnectorError):
            await jira_container.service.create_ticket(ALEX)
    assert list(fake_jira.issues) == ["IT-1", "IT-2"]
    fake_jira.search_lag = False
    assert (await jira_container.service.create_ticket(ALEX)).decision.rule == "TKT-04"


async def test_refused_create_can_be_retried(jira_container, fake_jira):
    fake_jira.fail[("POST", "/issue")] = 400
    with pytest.raises(ConnectorError):
        await jira_container.service.create_ticket(ALEX)
    fake_jira.fail.clear()
    assert (await jira_container.service.create_ticket(ALEX)).decision.allowed


async def test_unconfirmed_create_is_allowed_again_after_a_while(jira_container, monkeypatch):
    connector = jira_container.tickets._connectors["jira"]
    connector._unconfirmed[ALEX] = time.monotonic() - jira_module.SEARCH_CATCH_UP_SECONDS - 1
    assert await connector.find(ALEX) is None


async def test_the_right_ticket_is_chosen(jira_container, fake_jira):
    fake_jira.add("IT-5", ["H-10482"], "Done")  # a laptop ticket, not onboarding
    assert (await jira_container.tickets.find(JORDAN)).key == "IT-1"
    fake_jira.add("IT-7", ["H-10482", "onboarding"], "Open")
    assert (await jira_container.tickets.find(JORDAN)).key == "IT-7"
    assert (await jira_container.service.reopen_ticket(JORDAN, "IT-1")).decision.rule == "TKT-01"
    assert fake_jira.issues["IT-1"]["status"] == "Done"


async def test_archived_label_is_read_from_the_ticket_itself(jira_container, fake_jira, monkeypatch):
    fake_jira.issues["IT-1"]["labels"].append("poc-archived")
    connector = jira_container.tickets._connectors["jira"]

    async def stale_search(_):
        return ["IT-1"]

    monkeypatch.setattr(connector, "_search", stale_search)
    assert await connector.find(JORDAN) is None


@pytest.mark.parametrize("point", [("POST", "comment"), ("POST", "transitions")])
async def test_half_finished_reopen_is_completed_on_retry(jira_container, fake_jira, point):
    fake_jira.fail[point] = 500
    with pytest.raises(ConnectorError):
        await jira_container.service.reopen_ticket(JORDAN, "IT-1")
    fake_jira.fail.clear()
    # The AI words it differently the second time. That must not add a second comment.
    result = await jira_container.service.reopen_ticket(JORDAN, "IT-1", "Please assign Ledger reports today.")
    assert result.ticket.status == "Reopened" and "INV-71" in result.ticket.latest_comment
    assert len(fake_jira.issues["IT-1"]["comments"]) == 1


async def test_reset_puts_the_closing_note_back(jira_container):
    await jira_container.service.reopen_ticket(JORDAN, "IT-1")
    await jira_container.tickets.reset()
    ticket = await jira_container.tickets.find(JORDAN)
    assert ticket.is_closed and ticket.latest_comment == "Access set up. Closing this ticket."


async def test_simultaneous_reopens_make_one_change(jira_container, fake_jira):
    results = await asyncio.gather(*(jira_container.service.reopen_ticket(JORDAN, "IT-1") for _ in range(4)))
    assert sum(r.decision.allowed for r in results) == 1
    assert len(fake_jira.issues["IT-1"]["comments"]) == 1


# The agent


@pytest.fixture
def make_agent(container):
    index = KnowledgeIndex(load_chunks(container.settings.docs_dir), None, None)
    return lambda model: Agent(model, container.service, index)


async def test_leaving_during_a_change_lets_it_finish_and_keeps_reset_out(make_agent, container, monkeypatch):
    gate, original = asyncio.Event(), container.service.tickets.reopen

    async def slow(ticket, comment):
        await gate.wait()
        return await original(ticket, comment)

    monkeypatch.setattr(container.service.tickets, "reopen", slow)
    agent = make_agent(ScriptedModel([call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041")]))

    async def read():
        async for _ in agent.start("session-1", "operations", JORDAN, "q"):
            pass

    reader = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    reader.cancel()
    await asyncio.gather(reader, return_exceptions=True)
    assert agent.busy
    with pytest.raises(BusyError), agent.paused():
        pass
    gate.set()
    await asyncio.sleep(0.05)
    assert not agent.busy and not (await container.tickets.find(JORDAN)).is_closed


async def test_no_questions_while_the_demo_changes(make_agent):
    agent = make_agent(ScriptedModel("Hi."))
    with agent.paused(), pytest.raises(BusyError):
        agent.start("session-1", "operations", JORDAN, "q")
    assert not agent.busy


async def test_answer_that_never_started_does_not_block_forever(make_agent, monkeypatch):
    agent = make_agent(ScriptedModel("Hi."))
    agent.start("session-1", "operations", JORDAN, "q")
    assert agent.busy
    now = time.monotonic()
    monkeypatch.setattr("app.agent.runner.time.monotonic", lambda: now + 200)
    assert not agent.busy


async def test_sessions_do_not_share_history_or_sources(make_agent):
    model = ScriptedModel([call("search_guides", query="SOD-07")], "One.", "Two [Finance access profile § 3.3].")
    agent = make_agent(model)
    [e async for e in agent.start("session-1", "new_hire", JORDAN, "a")]
    events = [e async for e in agent.start("session-2", "new_hire", JORDAN, "b")]
    assert model.histories[-1] == [("user", "b")]
    assert next(e for e in events if e["type"] == "sources")["sources"][0]["verified"] is False


async def test_events_are_sent_while_the_model_is_still_working(make_agent):
    model = ScriptedModel("Done.")
    model.gate = asyncio.Event()
    body = type("Body", (), {"message": "q", "session_id": "session-1", "view": "operations", "employee_id": JORDAN})
    stream = (await chat(body, make_agent(model))).body_iterator
    first = await asyncio.wait_for(anext(stream), 1)
    assert "event: started" in first
    model.gate.set()
    assert "event: done" in [part async for part in stream][-1]


async def test_refused_and_failed_changes_are_logged(make_agent, container):
    request = call("submit_access_request", employee_id=ALEX, entitlement="Email")
    [e async for e in make_agent(ScriptedModel([request], "No.")).start("session-1", "manager", JORDAN, "q")]
    container.outages.set("tickets", True)
    reopen = call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041")
    [e async for e in make_agent(ScriptedModel([reopen], "No.")).start("session-1", "operations", JORDAN, "q")]
    log = [(e.title, e.outcome, e.rule) for e in container.evidence.events(JORDAN)]
    assert log == [("Submit access request", "blocked", "PRV-01"), ("Reopen the IT request", "error", None)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[Finance close guide § 2.1, § 9.9]", [True, False]),
        ("[Finance close guide § 2.1 and § 2.3]", [True, False]),
        ("[Made up guide § 9]", [False]),
        ("[Policy v2 § 9.9]", [False]),
        ("[Finance close guide §]", [False]),
    ],
)
def test_no_invented_citation_escapes_the_warning(text, expected):
    from app.config import Settings

    chunks = load_chunks(Settings(_env_file=None).docs_dir)
    known = {c.citation: c for c in chunks if c.citation == "Finance close guide § 2.1"}
    assert [s["verified"] for s in check_citations(text, known)] == expected


async def test_cut_off_answer_is_an_error():
    from google.genai import types

    from app.agent.llm import GeminiModel, ModelError

    class Models:
        async def generate_content_stream(self, **_):
            async def chunks():
                content = types.Content(role="model", parts=[types.Part(text="Half an ans")])
                candidate = types.Candidate(content=content, finish_reason=types.FinishReason.MAX_TOKENS)
                yield types.GenerateContentResponse(candidates=[candidate])

            return chunks()

    client = type("Client", (), {"aio": type("Aio", (), {"models": Models()})()})()
    with pytest.raises(ModelError, match="cut off"):
        [item async for item in GeminiModel(client, "m").stream("s", [], [])]
