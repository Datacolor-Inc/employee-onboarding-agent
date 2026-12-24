"""HTTP routes for the screens. Chat answers are streamed as server-sent events."""

import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.prompts import View
from app.agent.runner import Agent, BusyError, Event
from app.connectors.base import ConnectorError, valid_employee_id
from app.container import Container
from app.scenario import JORDAN, PREPARATION, STEPS, ScenarioError

router = APIRouter(prefix="/api")

EmployeeId = Annotated[str, Field(pattern=r"^H-\d{5}$")]


class ChatRequest(BaseModel):
    session_id: Annotated[str, Field(min_length=8, max_length=64)]
    view: View
    employee_id: EmployeeId
    message: Annotated[str, Field(min_length=1, max_length=2000)]


class OutageRequest(BaseModel):
    system: Literal["hr", "identity", "training", "tickets"]
    down: bool


class TicketSystemRequest(BaseModel):
    backend: Literal["jira", "mock"]


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_agent(request: Request) -> Agent:
    agent = request.app.state.agent
    if agent is None:
        raise HTTPException(503, "The AI model is not configured")
    return agent


ContainerDep = Annotated[Container, Depends(get_container)]
AgentDep = Annotated[Agent, Depends(get_agent)]


def demo_state(container: Container) -> dict:
    done = container.scenario.completed()
    return {
        "now": container.clock.now().isoformat(),
        "outages": container.outages.as_dict(),
        "steps": [{"id": step, "label": label, "done": step in done} for step, label in STEPS.items()],
        "ticket_system": container.tickets.backend,
        "ticket_systems": container.tickets.available,
        "model": container.settings.gemini_model,
    }


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/demo")
def get_demo(container: ContainerDep) -> dict:
    return demo_state(container)


@router.get("/hires")
async def list_hires(container: ContainerDep) -> list[dict]:
    try:
        hires = await container.service.hr.list_hires()
    except ConnectorError as error:
        raise HTTPException(503, str(error)) from error
    return [h.model_dump(mode="json") for h in hires]


@router.get("/hires/{employee_id}")
async def get_snapshot(employee_id: str, container: ContainerDep) -> dict:
    try:
        view = await container.service.snapshot(valid_employee_id(employee_id))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    data = view.model_dump(mode="json")
    if view.readiness:
        data["readiness"]["confirmed"] = view.readiness.confirmed
    return data


@router.get("/evidence")
def get_evidence(container: ContainerDep, employee_id: str | None = None) -> list[dict]:
    return [event.model_dump(mode="json") for event in container.evidence.events(employee_id)]


def _sse(event: Event) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(body: ChatRequest, agent: AgentDep) -> StreamingResponse:
    message = body.message.strip()
    if not message:
        raise HTTPException(422, "Type a question first")
    try:
        events = agent.start(body.session_id, body.view, body.employee_id, message)
    except BusyError as error:
        raise HTTPException(409, str(error)) from error

    async def stream() -> AsyncIterator[str]:
        async for event in events:
            yield _sse(event)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)


async def _not_while_answering(agent: AgentDep) -> AsyncIterator[None]:
    """Refuse demo changes during an answer, and answers during a demo change."""
    try:
        with agent.paused():
            yield
    except BusyError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/demo/steps/{step}", dependencies=[Depends(_not_while_answering)])
async def run_step(step: str, container: ContainerDep) -> dict:
    state = None
    if step == "ledger_confirmed":
        view = await container.service.snapshot(JORDAN)
        state = next((p.state for p in view.permissions if p.entitlement == PREPARATION), None)
    try:
        container.scenario.run(step, state)
    except ScenarioError as error:
        raise HTTPException(409, str(error)) from error
    return demo_state(container)


@router.post("/demo/outages")
def set_outage(body: OutageRequest, container: ContainerDep) -> dict:
    container.outages.set(body.system, body.down)
    return demo_state(container)


@router.post("/demo/tickets", dependencies=[Depends(_not_while_answering)])
def set_ticket_system(body: TicketSystemRequest, container: ContainerDep) -> dict:
    try:
        container.tickets.use(body.backend)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return demo_state(container)


@router.post("/demo/reset", dependencies=[Depends(_not_while_answering)])
async def reset(agent: AgentDep, container: ContainerDep) -> dict:
    container.scenario.reset()
    agent.forget_all()
    warning = None
    try:
        await container.tickets.reset()
    except ConnectorError as error:
        warning = f"Jira was not reset: {error}. Close the ticket in Jira or use the backup ticket system."
    return demo_state(container) | {"warning": warning}
