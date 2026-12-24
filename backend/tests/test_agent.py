import asyncio
import json

import httpx
import pytest
from google.genai import errors, types

from app.agent import llm, runner
from app.agent.citations import check_citations
from app.agent.llm import GeminiModel, ModelError, ModelTurn, TextDelta
from app.agent.runner import Agent, BusyError
from app.agent.tools import tools_for
from app.knowledge.chunker import load_chunks
from app.knowledge.index import KnowledgeIndex
from tests.conftest import ALEX, JORDAN
from tests.fake_llm import ScriptedModel, call


@pytest.fixture
def make_agent(container):
    index = KnowledgeIndex(load_chunks(container.settings.docs_dir), None, None)
    return lambda model: Agent(model, container.service, index)


async def ask(agent, view="operations", employee=JORDAN, text="Is Jordan ready?", session="session-1"):
    return [event async for event in agent.start(session, view, employee, text)]


def of(events, kind):
    return [e for e in events if e["type"] == kind]


async def test_events_arrive_in_order_and_ticket_really_reopens(make_agent, container):
    model = ScriptedModel(
        [call("get_access", employee_id=JORDAN), call("find_ticket", employee_id=JORDAN)],
        [call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041")],
        "Not ready. Ledger reports is missing.",
    )
    events = await ask(make_agent(model))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "started" and kinds[-2:] == ["sources", "done"]
    assert kinds[1:7] == ["tool_started"] * 2 + ["tool_finished"] * 2 + ["tool_started", "tool_finished"]
    assert of(events, "tool_finished")[-1]["status"] == "changed"
    assert "".join(e["text"] for e in of(events, "text")).strip() == "Not ready. Ledger reports is missing."
    assert not (await container.tickets.find(JORDAN)).is_closed


async def test_rules_win_even_when_the_model_insists(make_agent, container):
    container.outages.set("identity", True)
    model = ScriptedModel(
        [call("get_access", employee_id=JORDAN)],
        [call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041")],
        "Could not verify.",
    )
    finished = of(await ask(make_agent(model)), "tool_finished")
    assert finished[0]["status"] == "error" and "unverified" in finished[0]["result"]["note"]
    assert "EVD-01" in finished[1]["summary"]
    assert (await container.tickets.find(JORDAN)).is_closed


@pytest.mark.parametrize(
    ("view", "name", "args"),
    [
        ("manager", "reopen_ticket", {"employee_id": JORDAN, "ticket_key": "IT-2041"}),
        ("manager", "find_ticket", {"employee_id": JORDAN}),
        ("new_hire", "submit_access_request", {"employee_id": JORDAN, "entitlement": "Email"}),
        ("manager", "create_ticket", {"employee_id": JORDAN}),
        ("operations", "submit_access_request", {"employee_id": JORDAN, "entitlement": "Email"}),
        ("operations", "delete_everything", {}),
    ],
)
async def test_tools_outside_the_view_do_not_run(make_agent, view, name, args):
    model = ScriptedModel([call(name, **args)], "No.")
    finished = of(await ask(make_agent(model), view=view), "tool_finished")
    assert finished[0]["status"] == "error" and "not available" in finished[0]["summary"]


def test_only_declared_tools_change_things():
    assert {t.name for t in tools_for("new_hire") if t.changes} == {"reopen_ticket", "create_ticket"}
    assert {t.name for t in tools_for("manager") if t.changes} == {"submit_access_request"}
    assert {t.name for t in tools_for("operations") if t.changes} == {"reopen_ticket", "create_ticket"}


@pytest.mark.parametrize("view", ["new_hire", "manager"])
@pytest.mark.parametrize("tool", ["get_hire", "get_access", "get_training", "get_role_requirements"])
async def test_other_peoples_records_are_private(make_agent, view, tool):
    model = ScriptedModel([call(tool, employee_id=ALEX)], "No.")
    finished = of(await ask(make_agent(model), view=view), "tool_finished")
    assert finished[0]["status"] == "blocked" and "PRV-01" in finished[0]["summary"]
    assert "Alex" not in json.dumps(finished)


@pytest.mark.parametrize(
    "args", [{}, {"employee_id": ""}, {"employee_id": 10482}, {"employee_id": "Jordan"}, {"employee_id": None}]
)
async def test_bad_arguments_become_readable_errors(make_agent, args):
    model = ScriptedModel([call("get_access", **args)], "Sorry.")
    events = await ask(make_agent(model))
    assert of(events, "tool_finished")[0]["status"] == "error" and events[-1]["type"] == "done"


async def test_manager_request_is_blocked_with_a_review(make_agent, container):
    args = {"employee_id": JORDAN, "entitlement": "Ledger journal approval"}
    model = ScriptedModel([call("submit_access_request", **args)], "Blocked.")
    result = of(await ask(make_agent(model), view="manager"), "tool_finished")[0]
    assert result["status"] == "blocked" and result["result"]["review"]["key"] == "REV-87"
    assert "No access was granted" in result["result"]["note"]


async def test_citations_are_checked(make_agent):
    model = ScriptedModel(
        [call("search_guides", query="segregation of duties SOD-07")],
        "No [Finance access profile § 3.3]. Also [Made up guide § 9.9] and [not a citation].",
    )
    sources = of(await ask(make_agent(model), view="new_hire"), "sources")[0]["sources"]
    assert [(s["citation"], s["verified"]) for s in sources] == [
        ("Finance access profile § 3.3", True),
        ("Made up guide § 9.9", False),
    ]
    assert sources[0]["text"] and "text" not in sources[1]


def test_citation_formats():
    chunk = load_chunks(runner_docs())[0]
    known = {chunk.citation: chunk}
    assert check_citations(f"[{chunk.citation.lower()}]", known)[0]["verified"]
    assert len(check_citations(f"[{chunk.citation}; Other guide § 1.1] [{chunk.citation}]", known)) == 2
    assert check_citations("No citations § 1.1 outside brackets", known) == []


def runner_docs():
    from app.config import Settings

    return Settings(_env_file=None).docs_dir


async def test_access_check_carries_the_rules_verdict(make_agent, container):
    async def status():
        result = of(
            await ask(make_agent(ScriptedModel([call("get_access", employee_id=JORDAN)], "Ok."))), "tool_finished"
        )
        return result[0]["result"].get("readiness", {}).get("status")

    assert await status() == "gap"
    container.scenario.run("grant_access")
    assert await status() == "staged"
    container.outages.set("hr", True)
    assert await status() is None


async def test_new_hire_can_report_missing_access(make_agent, container):
    message = "Jordan cannot open Ledger reports and needs it for the month-end close. Please assign it."
    reopen = call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041", message=message)
    result = of(await ask(make_agent(ScriptedModel([reopen], "Done.")), view="new_hire"), "tool_finished")[0]
    comment = result["result"]["ticket"]["latest_comment"]
    assert result["status"] == "changed" and message in comment and "Verified: identity check INV-71" in comment


@pytest.mark.parametrize("name", ["find_ticket", "reopen_ticket", "create_ticket"])
async def test_new_hire_cannot_touch_another_persons_ticket(make_agent, container, name):
    model = ScriptedModel(
        [call(name, employee_id=ALEX, ticket_key="IT-2041", message="Development environment")], "No."
    )
    result = of(await ask(make_agent(model), view="new_hire"), "tool_finished")[0]
    assert "PRV-01" in result["summary"] and await container.tickets.find(ALEX) is None


async def test_new_hire_report_without_a_gap_changes_nothing(make_agent, container):
    container.scenario.run("grant_access")
    reopen = call("reopen_ticket", employee_id=JORDAN, ticket_key="IT-2041", message="Ledger reports is broken")
    result = of(await ask(make_agent(ScriptedModel([reopen], "No.")), view="new_hire"), "tool_finished")[0]
    assert "EVD-02" in result["summary"] and (await container.tickets.find(JORDAN)).is_closed


async def test_guides_still_work_without_hr(make_agent, container):
    container.outages.set("hr", True)
    model = ScriptedModel([call("search_guides", query="journal ledger training")], "Ok.")
    result = of(await ask(make_agent(model), view="new_hire"), "tool_finished")[0]["result"]
    assert result["searched_for_role"] == "everyone"
    assert not any("Finance" in s["cite_as"] for s in result["sections"])


async def test_conversation_is_kept_per_person_and_view(make_agent):
    model = ScriptedModel("One.", "Two.", "Three.", "Four.")
    agent = make_agent(model)
    await ask(agent, text="first")
    await ask(agent, text="second")
    await ask(agent, text="third", employee=ALEX)
    await ask(agent, text="fourth", view="manager")
    assert [len(h) for h in model.histories] == [1, 3, 1, 1]


async def test_failed_answer_leaves_history_clean(make_agent):
    problem = ModelError("The AI model is not available right now.")
    model = ScriptedModel([call("get_hire", employee_id=JORDAN)], problem, "Fine.")
    agent = make_agent(model)
    events = await ask(agent)
    assert events[-1] == {"type": "error", "message": "The AI model is not available right now."}
    await ask(agent, text="again")
    assert model.histories[-1] == [("user", "again")]


async def test_unexpected_error_hides_details(make_agent):
    events = await ask(make_agent(ScriptedModel(RuntimeError("secret detail"))))
    assert events[-1]["type"] == "error" and "secret" not in events[-1]["message"]


async def test_empty_replies(make_agent):
    assert (await ask(make_agent(ScriptedModel("", "Better."))))[-1]["type"] == "done"
    assert (await ask(make_agent(ScriptedModel("", ""))))[-1]["type"] == "error"


async def test_endless_tool_calls_are_stopped(make_agent):
    steps = [[call("get_hire", employee_id=JORDAN)] for _ in range(runner.MAX_STEPS + 1)]
    events = await ask(make_agent(ScriptedModel(*steps)))
    assert "too many steps" in events[-1]["message"]


async def test_slow_run_is_stopped(make_agent, monkeypatch):
    monkeypatch.setattr(runner, "RUN_TIMEOUT_SECONDS", 0.05)
    model = ScriptedModel("never")
    model.gate = asyncio.Event()
    agent = make_agent(model)
    assert "too long" in (await ask(agent))[-1]["message"]
    assert not agent.busy


async def test_second_question_waits_its_turn(make_agent):
    model = ScriptedModel("One.")
    model.gate = asyncio.Event()
    agent = make_agent(model)
    first = asyncio.create_task(ask(agent))
    await asyncio.sleep(0.01)
    with pytest.raises(BusyError):
        agent.start("session-1", "operations", JORDAN, "again")
    model.gate.set()
    assert (await first)[-1]["type"] == "done" and not agent.busy


async def test_leaving_mid_answer_frees_the_conversation(make_agent):
    agent = make_agent(ScriptedModel([call("get_hire", employee_id=JORDAN)], "Done."))
    events = agent.start("session-1", "operations", JORDAN, "q")
    await anext(events)
    await anext(events)
    await events.aclose()
    assert not agent.busy


async def test_evidence_records_checks_but_not_questions(make_agent, container):
    model = ScriptedModel([call("search_guides", query="my private health question")], "Ok.")
    await ask(make_agent(model), view="new_hire")
    log = json.dumps([e.model_dump(mode="json") for e in container.evidence.events()])
    assert "Search guides and videos" in log and "health" not in log


# Gemini adapter


class FakeStream:
    """Stands in for client.aio.models. Each attempt is an exception or a list of response parts."""

    def __init__(self, *attempts):
        self.attempts = list(attempts)
        self.calls = 0
        self.aio = self.models = self

    async def generate_content_stream(self, **_):
        self.calls += 1
        attempt = self.attempts.pop(0)
        if isinstance(attempt, Exception):
            raise attempt

        async def chunks():
            for part in attempt:
                if isinstance(part, Exception):
                    raise part
                content = types.Content(role="model", parts=[part])
                yield types.GenerateContentResponse(candidates=[types.Candidate(content=content)])

        return chunks()


def api_error(code):
    return errors.APIError(code, {"error": {"message": "simulated"}})


@pytest.fixture
def no_wait(monkeypatch):
    async def skip(_):
        return None

    monkeypatch.setattr(llm.asyncio, "sleep", skip)


async def collect(fake):
    return [item async for item in GeminiModel(fake, "m").stream("s", [], [])]


async def test_gemini_keeps_every_part_and_hides_thoughts():
    parts = [
        types.Part(text="thinking", thought=True),
        types.Part(function_call=types.FunctionCall(name="get_hire", args={"employee_id": JORDAN}),
                   thought_signature=b"sig"),
        types.Part(text="Hello"),
    ]  # fmt: skip
    items = await collect(FakeStream(parts))
    assert [i.text for i in items if isinstance(i, TextDelta)] == ["Hello"]
    turn = items[-1]
    assert isinstance(turn, ModelTurn) and turn.message.parts == parts
    assert turn.calls[0].name == "get_hire" and turn.calls[0].id.startswith("local-")
    reply = GeminiModel(FakeStream(), "m").tool_results([(turn.calls[0], {"a": 1})])
    assert reply.parts[0].function_response.id is None


@pytest.mark.parametrize("problem", [api_error(429), api_error(503), httpx.ReadTimeout("slow")])
async def test_gemini_retries_temporary_problems(no_wait, problem):
    fake = FakeStream(problem, problem, [types.Part(text="ok")])
    assert (await collect(fake))[-1].text == "ok" and fake.calls == 3


async def test_gemini_gives_up(no_wait):
    for fake, calls in ((FakeStream(*[api_error(429)] * 4), 4), (FakeStream(api_error(400)), 1)):
        with pytest.raises(ModelError):
            await collect(fake)
        assert fake.calls == calls


async def test_gemini_never_repeats_text_already_shown(no_wait):
    fake = FakeStream([types.Part(text="Hel"), api_error(503)], [types.Part(text="Hello")])
    with pytest.raises(ModelError):
        await collect(fake)
    assert fake.calls == 1
