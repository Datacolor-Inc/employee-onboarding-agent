"""The agent's tools. Each one is a thin, checked wrapper around the onboarding service."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.agent.prompts import View
from app.connectors.base import ConnectorError, NotFoundError, valid_employee_id
from app.domain.profiles import known_entitlements, profile_for
from app.knowledge.chunker import Chunk
from app.knowledge.index import KnowledgeIndex
from app.service import AGENT, ActionResult, OnboardingService


@dataclass
class ToolContext:
    """Who is asking and about whom. Set by the server, never by the model."""

    view: View
    employee_id: str
    service: OnboardingService
    index: KnowledgeIndex
    retrieved: dict[str, Chunk] = field(default_factory=dict)


@dataclass
class ToolOutcome:
    status: str  # ok, error, not_found, blocked, held, needs_owner, no_action, changed or submitted
    summary: str  # one line for the screen
    data: dict[str, Any]  # what the model receives


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[ToolOutcome]]


@dataclass(frozen=True)
class Tool:
    name: str
    label: str
    system: str
    description: str
    handler: Handler
    views: frozenset[str]
    parameters: dict[str, Any]
    changes: bool = False
    optional: frozenset[str] = frozenset()  # expected from the model, but handled when missing

    def declaration(self) -> dict[str, Any]:
        schema = {"type": "object", "properties": self.parameters, "required": list(self.parameters)}
        return {"name": self.name, "description": self.description, "parameters_json_schema": schema}


class AccessDeniedError(Exception):
    """The person asking may not see this employee."""


def _employee(context: ToolContext, args: dict[str, Any]) -> str:
    employee_id = valid_employee_id(args["employee_id"])
    if context.view != "operations" and employee_id != context.employee_id:
        raise AccessDeniedError("This view can only use the records of the employee on screen.")
    return employee_id


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


async def _get_hire(context: ToolContext, args: dict) -> ToolOutcome:
    hire = await context.service.hr.get_hire(_employee(context, args))
    start = f"{hire.start_date:%b} {hire.start_date.day}, {hire.start_date.year}"
    return ToolOutcome("ok", f"{hire.name}, {hire.job_title}, starts {start}", hire.model_dump(mode="json"))


async def _get_role_requirements(context: ToolContext, args: dict) -> ToolOutcome:
    hire = await context.service.hr.get_hire(_employee(context, args))
    profile = profile_for(hire.job_code)
    if profile is None:
        data = {"job_code": hire.job_code, "profile": None, "route_to": "People Operations"}
        return ToolOutcome("held", f"Job code {hire.job_code or 'blank'} has no approved profile", data)
    data = {
        "job_code": hire.job_code,
        "day_one_tools": list(profile.day_one),
        "released_after_training": list(profile.after_training),
        "owner_approval_only": list(profile.owner_approval),
        "required_courses": list(profile.required_courses),
        "never_combined": [sorted(pair) for pair in profile.never_combined],
    }
    return ToolOutcome("ok", f"{_count(len(profile.day_one), 'tool')} needed on day one", data)


async def _get_access(context: ToolContext, args: dict) -> ToolOutcome:
    record = await context.service.inventory(_employee(context, args))
    data = record.model_dump(mode="json")
    readiness = await context.service.assess(record.employee_id, record)
    if readiness:
        data["readiness"] = readiness.model_dump(mode="json", include={"status", "summary", "missing", "owner"})
    signed_in = sum(s.success for s in record.sign_ins)
    summary = f"{_count(len(record.assignments), 'tool')} assigned, {_count(signed_in, 'sign-in')} recorded"
    if not record.complete:
        return ToolOutcome("error", f"{record.record_id} is incomplete, so it proves nothing", data)
    return ToolOutcome("ok", summary, data)


async def _get_training(context: ToolContext, args: dict) -> ToolOutcome:
    courses = await context.service.training.get_courses(_employee(context, args))
    data = {
        "courses": [c.model_dump(mode="json", exclude={"employee_id"}) for c in courses],
        "note": "A pass counts only with its own completion_id. A pass without one is not proof.",
    }
    passed = [c for c in courses if c.status == "passed"]
    proven = sum(bool((c.completion_id or "").strip()) for c in passed)
    summary = f"{len(passed)} of {len(courses)} courses passed"
    if proven < len(passed):
        summary += f", {len(passed) - proven} without a completion ID"
    return ToolOutcome("ok", summary, data)


async def _find_ticket(context: ToolContext, args: dict) -> ToolOutcome:
    ticket = await context.service.tickets.find(_employee(context, args))
    if ticket is None:
        return ToolOutcome("not_found", "No IT request exists", {"ticket": None})
    return ToolOutcome("ok", f"{ticket.key} is {ticket.status}", {"ticket": ticket.model_dump(mode="json")})


def _action_outcome(result: ActionResult, done: str) -> ToolOutcome:
    decision = result.decision
    data = result.model_dump(mode="json", exclude_none=True)
    if decision.allowed:
        return ToolOutcome(done, "", data)
    return ToolOutcome(decision.outcome, f"{decision.rule}: {decision.reason}", data)


def _message(args: dict[str, Any]) -> str:
    message = args.get("message")
    return message if isinstance(message, str) else ""


async def _reopen_ticket(context: ToolContext, args: dict) -> ToolOutcome:
    result = await context.service.reopen_ticket(_employee(context, args), args["ticket_key"], _message(args))
    outcome = _action_outcome(result, "changed")
    if result.decision.allowed and result.ticket:
        outcome.summary = f"{result.ticket.key} is now {result.ticket.status}, assigned to {result.decision.route_to}"
    return outcome


async def _create_ticket(context: ToolContext, args: dict) -> ToolOutcome:
    result = await context.service.create_ticket(_employee(context, args), _message(args))
    outcome = _action_outcome(result, "changed")
    if result.decision.allowed and result.ticket:
        outcome.summary = f"{result.ticket.key} created for {result.decision.route_to}"
    return outcome


async def _submit_access_request(context: ToolContext, args: dict) -> ToolOutcome:
    result = await context.service.request_access(_employee(context, args), args["entitlement"])
    outcome = _action_outcome(result, "submitted")
    outcome.data["note"] = "No access was granted. Only the named owner can grant it."
    if result.decision.allowed:
        outcome.summary = f"Sent to {result.decision.route_to}. Nothing granted yet"
    return outcome


async def _search_guides(context: ToolContext, args: dict) -> ToolOutcome:
    role = state = None
    try:
        hire = await context.service.hr.get_hire(context.employee_id)
        profile = profile_for(hire.job_code)
        role, state = (profile.role if profile else None), hire.work_state
    except ConnectorError:
        pass  # without a confirmed role, search only the guides that apply to everyone
    result = await context.index.search(args["query"], role=role, state=state)
    sections = []
    for hit in result.hits:
        context.retrieved[hit.chunk.citation] = hit.chunk
        sections.append(
            {"cite_as": f"[{hit.chunk.citation}]", "heading": hit.chunk.heading, "text": hit.chunk.text,
             "owner": hit.chunk.owner, "source": "course video" if hit.chunk.video_url else "guide"}
        )  # fmt: skip
    data = {
        "sections": sections,
        "searched_for_role": role or "everyone",
        "note": "These are the closest sections. They may not answer the question.",
    }
    closest = sorted(result.hits, key=lambda hit: hit.score, reverse=True)[:2]
    names = ", ".join(hit.chunk.citation for hit in closest)
    if not sections:
        return ToolOutcome("not_found", "No matching guide section", data)
    return ToolOutcome("ok", f"{_count(len(sections), 'section')}, closest: {names}", data)


EMPLOYEE = {"employee_id": {"type": "string", "description": "Employee ID, such as H-10482"}}
ALL_VIEWS = frozenset({"operations", "new_hire", "manager"})
TICKET_VIEWS = frozenset({"operations", "new_hire"})
MESSAGE = {
    "message": {
        "type": "string",
        "description": "The comment for IT, in your own words, 2 to 4 plain sentences: who is affected, exactly which "
        "tools are missing by name, when they are needed, and what IT should do. Only facts from your tools. No "
        "personal details. Verified evidence, owner and deadline are added underneath automatically.",
    }
}

TOOLS = (
    Tool("get_hire", "Look up role and start date", "HR",
         "Get the HR record: name, job code, manager, start date and work state.",
         _get_hire, ALL_VIEWS, EMPLOYEE),
    Tool("get_role_requirements", "List tools for this role", "Access profiles",
         "Get the approved access profile for the hire's job code: day-one tools, required courses and restrictions.",
         _get_role_requirements, ALL_VIEWS, EMPLOYEE),
    Tool("get_access", "Check current access", "Identity",
         "Get what the identity system confirms: assigned tools with their activation dates, and sign-ins.",
         _get_access, ALL_VIEWS, EMPLOYEE),
    Tool("get_training", "Check training progress", "Learning",
         "Get assigned courses with due dates, status, completion IDs and video links.",
         _get_training, ALL_VIEWS, EMPLOYEE),
    Tool("find_ticket", "Find the IT request", "Service desk",
         "Find the employee's access setup ticket and its status. A closed ticket is not proof of access.",
         _find_ticket, TICKET_VIEWS, EMPLOYEE),
    Tool("reopen_ticket", "Reopen the IT request", "Service desk",
         "Reopen the employee's existing closed ticket. Use only when the identity system confirms missing access. "
         "The evidence and deadline are added automatically.",
         _reopen_ticket, TICKET_VIEWS,
         {**EMPLOYEE, "ticket_key": {"type": "string", "description": "Ticket number from find_ticket"}, **MESSAGE},
         changes=True, optional=frozenset(MESSAGE)),
    Tool("create_ticket", "Create an IT request", "Service desk",
         "Create a setup ticket. Use only when access is confirmed missing and find_ticket returned no ticket.",
         _create_ticket, TICKET_VIEWS, {**EMPLOYEE, **MESSAGE}, changes=True, optional=frozenset(MESSAGE)),
    Tool("submit_access_request", "Submit access request", "Rules engine",
         "Submit a manager's request for access. The rules engine decides. This never grants access by itself.",
         _submit_access_request, frozenset({"manager"}),
         {**EMPLOYEE, "entitlement": {"type": "string", "enum": list(known_entitlements())}}, changes=True),
    Tool("search_guides", "Search guides and videos", "Knowledge base",
         "Search the approved onboarding guides and the course video transcripts that apply to the employee in view.",
         _search_guides, ALL_VIEWS, {"query": {"type": "string", "description": "What to look for, in plain words"}}),
)  # fmt: skip
_BY_NAME = {tool.name: tool for tool in TOOLS}


def tools_for(view: View) -> list[Tool]:
    return [tool for tool in TOOLS if view in tool.views]


def find_tool(view: View, name: str) -> Tool | None:
    tool = _BY_NAME.get(name)
    return tool if tool and view in tool.views else None


async def run_tool(context: ToolContext, tool: Tool | None, args: dict[str, Any]) -> ToolOutcome:
    """Run one tool. Every failure becomes a result the model can read, never an exception."""
    if tool is None:
        return ToolOutcome("error", "That tool is not available here", {"error": "This tool is not available here."})
    employee_id = context.employee_id
    logged = False
    try:
        for name in tool.parameters.keys() - tool.optional:
            if not isinstance(args.get(name), str) or not args[name].strip():
                raise ValueError(f"{name} is required")
        if "employee_id" in tool.parameters:
            employee_id = _employee(context, args)
        outcome = await tool.handler(context, args)
    except NotFoundError as error:
        outcome = ToolOutcome("not_found", str(error), {"error": str(error)})
    except ConnectorError as error:
        logged = error.logged
        note = "The result is unverified. Do not treat this as missing access."
        outcome = ToolOutcome("error", str(error), {"error": str(error), "note": note})
    except AccessDeniedError as error:
        outcome = ToolOutcome("blocked", f"PRV-01: {error}", {"error": str(error), "rule": "PRV-01"})
    except ValueError as error:
        outcome = ToolOutcome("error", str(error), {"error": str(error)})
    decided = "decision" in outcome.data
    if not decided and not logged:
        # The service logs decisions and changes itself. The search text is left out because it may be personal.
        context.service.evidence.record(
            employee_id=employee_id,
            actor=AGENT,
            kind="decision" if tool.changes else "check",
            title=tool.label,
            detail="Guides searched" if tool.name == "search_guides" and outcome.status == "ok" else outcome.summary,
            outcome=outcome.status,
            rule=outcome.data.get("rule"),
        )
    outcome.data = {"status": outcome.status, **outcome.data}
    return outcome
