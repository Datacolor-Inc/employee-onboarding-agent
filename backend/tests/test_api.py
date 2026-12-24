import json
import time

import pytest
from fastapi.testclient import TestClient

from app.container import build_container
from app.main import create_app
from tests.conftest import JORDAN
from tests.fake_jira import FakeJira
from tests.fake_llm import ScriptedModel, call

ASK = {"session_id": "session-1", "view": "operations", "employee_id": JORDAN, "message": "Is Jordan ready?"}


@pytest.fixture
def model():
    return ScriptedModel()


@pytest.fixture
def client(settings, model):
    with TestClient(create_app(settings, container=build_container(settings), model=model)) as c:
        yield c


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_screens_load(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert len(client.get("/api/hires").json()) == 3
    view = client.get(f"/api/hires/{JORDAN}").json()
    assert view["readiness"]["status"] == "gap" and view["readiness"]["confirmed"] == 3
    demo = client.get("/api/demo").json()
    assert demo["ticket_systems"] == ["mock"] and not any(s["done"] for s in demo["steps"])


def test_chat_streams_events(client, model):
    model.steps = [[call("get_access", employee_id=JORDAN)], "Não está pronto — wait."]
    response = client.post("/api/chat", json=ASK)
    assert response.headers["content-type"].startswith("text/event-stream")
    kinds = [e["type"] for e in events(response)]
    assert kinds[:3] == ["started", "tool_started", "tool_finished"] and kinds[-1] == "done"


@pytest.mark.parametrize(
    "change",
    [{"message": ""}, {"message": "   "}, {"message": "x" * 2001}, {"view": "admin"}, {"employee_id": "Jordan"},
     {"session_id": "x"}],
)  # fmt: skip
def test_bad_questions_are_refused(client, change):
    assert client.post("/api/chat", json=ASK | change).status_code == 422


def test_bad_requests(client):
    assert client.get("/api/hires/nope").status_code == 422
    assert client.get("/api/hires/H-99999").json()["hire"] is None
    assert client.post("/api/demo/outages", json={"system": "payroll", "down": True}).status_code == 422
    assert client.post("/api/demo/steps/nonsense").status_code == 409
    assert client.post("/api/demo/tickets", json={"backend": "jira"}).status_code == 409
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_demo_controls_and_reset(client):
    client.post("/api/demo/outages", json={"system": "hr", "down": True})
    assert client.get("/api/hires").status_code == 503
    client.post("/api/demo/outages", json={"system": "hr", "down": False})
    assert client.post("/api/demo/steps/ledger_confirmed").status_code == 409
    for step in ("grant_access", "day_one", "courses_reported", "receipt_returned", "ledger_confirmed"):
        assert client.post(f"/api/demo/steps/{step}").status_code == 200, step
    assert client.get(f"/api/hires/{JORDAN}").json()["permissions"][0]["state"] == "active"
    assert client.get(f"/api/evidence?employee_id={JORDAN}").json()
    state = client.post("/api/demo/reset").json()
    assert state["warning"] is None and not any(s["done"] for s in state["steps"])
    assert client.get("/api/evidence").json() == []


def test_reset_reports_a_jira_problem(settings):
    from app.connectors.jira import JiraTickets

    fake = FakeJira()
    fake.fail[("GET", "/search")] = 500
    parts = build_container(settings, jira=JiraTickets(fake.client(), "IT"))
    with TestClient(create_app(settings, container=parts, model=ScriptedModel())) as c:
        assert "Jira was not reset" in c.post("/api/demo/reset").json()["warning"]


def test_controls_wait_for_the_answer(client):
    client.app.state.agent._session("s", "operations", JORDAN).busy_since = time.monotonic()
    for path, body in (("steps/grant_access", None), ("reset", None), ("tickets", {"backend": "mock"})):
        assert client.post(f"/api/demo/{path}", json=body).status_code == 409


def test_starts_without_google(settings):
    async def broken(_):
        return ScriptedModel("Still here."), None

    with TestClient(create_app(settings, container=build_container(settings), connect_google=broken)) as c:
        assert events(c.post("/api/chat", json=ASK))[-1]["type"] == "done"
