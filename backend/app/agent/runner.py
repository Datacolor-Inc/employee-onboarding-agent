"""The agent loop: stream the model, run the tools it asks for, and report each step as an event."""

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from app.agent.citations import check_citations
from app.agent.llm import LanguageModel, ModelError, ModelTurn, TextDelta, ToolCall
from app.agent.prompts import View, system_prompt
from app.agent.tools import Tool, ToolContext, ToolOutcome, find_tool, run_tool, tools_for
from app.knowledge.chunker import Chunk
from app.knowledge.index import KnowledgeIndex
from app.service import OnboardingService

logger = logging.getLogger(__name__)

MAX_STEPS = 10
MAX_SESSIONS = 200
MAX_QUESTIONS_KEPT = 12
RUN_TIMEOUT_SECONDS = 150

Event = dict[str, Any]


class BusyError(Exception):
    """This conversation is still answering the previous question."""


@dataclass
class Session:
    exchanges: list[list[Any]] = field(default_factory=list)  # one list of messages per question
    retrieved: dict[str, Chunk] = field(default_factory=dict)
    busy_since: float | None = None

    @property
    def busy(self) -> bool:
        # The limit covers a browser that left before its answer started, which nothing else would clean up.
        return self.busy_since is not None and time.monotonic() - self.busy_since < RUN_TIMEOUT_SECONDS + 10


class Agent:
    def __init__(self, model: LanguageModel, service: OnboardingService, index: KnowledgeIndex) -> None:
        self._model = model
        self._service = service
        self._index = index
        self._sessions: OrderedDict[tuple[str, View, str], Session] = OrderedDict()

        self._changes: set[asyncio.Task] = set()  # still running, even if the browser has left
        self._paused = False

    @property
    def busy(self) -> bool:
        return self._paused or bool(self._changes) or any(s.busy for s in self._sessions.values())

    @contextmanager
    def paused(self) -> Iterator[None]:
        """Keep new questions out while the demo state changes."""
        if self.busy:
            raise BusyError("Wait for the current answer to finish first")
        self._paused = True
        try:
            yield
        finally:
            self._paused = False

    def forget_all(self) -> None:
        self._sessions.clear()

    def _session(self, session_id: str, view: View, employee_id: str) -> Session:
        # A conversation belongs to one view and one employee, so nothing carries over between people.
        key = (session_id, view, employee_id)
        session = self._sessions.setdefault(key, Session())
        self._sessions.move_to_end(key)
        idle = [k for k, s in self._sessions.items() if not s.busy and k != key]
        for old in idle[: max(0, len(self._sessions) - MAX_SESSIONS)]:
            del self._sessions[old]
        return session

    def start(self, session_id: str, view: View, employee_id: str, question: str) -> AsyncIterator[Event]:
        """Reserve the conversation now, so a second question is refused before streaming begins."""
        if self._paused:
            raise BusyError("The demo is being updated. Try again in a moment.")
        session = self._session(session_id, view, employee_id)
        if session.busy:
            raise BusyError("Please wait for the current answer to finish.")
        session.busy_since = time.monotonic()
        return self._run(session, view, employee_id, question)

    async def _run(self, session: Session, view: View, employee_id: str, question: str) -> AsyncIterator[Event]:
        started = time.monotonic()
        context = ToolContext(view, employee_id, self._service, self._index, session.retrieved)
        exchange = [self._model.user_message(question)]
        try:
            async with asyncio.timeout(RUN_TIMEOUT_SECONDS):
                yield {"type": "started"}
                answer = ""
                async for event in self._steps(session, exchange, context):
                    if event["type"] == "answer":
                        answer = event["text"]
                        continue
                    yield event
                # Saved only when complete: a half-finished exchange would break the next question.
                session.exchanges = [*session.exchanges, exchange][-MAX_QUESTIONS_KEPT:]
                yield {"type": "sources", "sources": check_citations(answer, session.retrieved)}
                yield {"type": "done", "seconds": round(time.monotonic() - started, 1)}
        except ModelError as error:
            yield {"type": "error", "message": str(error)}
        except TimeoutError:
            yield {"type": "error", "message": "This took too long, so it was stopped."}
        except Exception:
            logger.exception("The agent run failed")
            yield {"type": "error", "message": "Something went wrong while answering."}
        finally:
            session.busy_since = None

    async def _steps(self, session: Session, exchange: list[Any], context: ToolContext) -> AsyncIterator[Event]:
        declarations = [tool.declaration() for tool in tools_for(context.view)]
        earlier = [message for past in session.exchanges for message in past]
        empty_replies = 0
        for step in range(1, MAX_STEPS + 1):
            system = system_prompt(context.view, context.employee_id, self._service.now())
            turn: ModelTurn | None = None
            async for item in self._model.stream(system, [*earlier, *exchange], declarations):
                if isinstance(item, TextDelta):
                    yield {"type": "text", "step": step, "text": item.text}
                else:
                    turn = item
            if turn is None or not (turn.calls or turn.text.strip()):
                empty_replies += 1
                if empty_replies > 1:
                    raise ModelError("The AI model returned an empty answer. Please try again.")
                continue
            exchange.append(turn.message)
            if not turn.calls:
                yield {"type": "answer", "text": turn.text}
                return
            results: dict[str, ToolOutcome] = {}
            async for event in self._run_tools(turn.calls, context, results, step):
                yield event
            exchange.append(self._model.tool_results([(call, results[call.id].data) for call in turn.calls]))
        raise ModelError("This needed too many steps, so it was stopped. Check the evidence log for what was done.")

    async def _run_tools(
        self, calls: list[ToolCall], context: ToolContext, results: dict[str, ToolOutcome], step: int
    ) -> AsyncIterator[Event]:
        """Run checks together, then changes one at a time and in order."""
        planned = [(call, find_tool(context.view, call.name)) for call in calls]
        checks = [(call, tool) for call, tool in planned if not (tool and tool.changes)]
        changes = [(call, tool) for call, tool in planned if tool and tool.changes]

        for call, tool in checks:
            yield self._started(call, tool, step)
        tasks = [asyncio.create_task(self._timed(call, tool, context)) for call, tool in checks]
        try:
            for next_done in asyncio.as_completed(tasks):
                call, outcome, seconds = await next_done
                results[call.id] = outcome
                yield self._finished(call, outcome, seconds)
        finally:
            for task in tasks:
                task.cancel()

        for call, tool in changes:
            yield self._started(call, tool, step)
            # Shielded: closing the browser must not leave a ticket half updated.
            task = asyncio.create_task(self._timed(call, tool, context))
            self._changes.add(task)
            task.add_done_callback(self._changes.discard)
            _, outcome, seconds = await asyncio.shield(task)
            results[call.id] = outcome
            yield self._finished(call, outcome, seconds)

    @staticmethod
    async def _timed(call: ToolCall, tool: Tool | None, context: ToolContext) -> tuple[ToolCall, ToolOutcome, float]:
        started = time.monotonic()
        outcome = await run_tool(context, tool, call.args)
        return call, outcome, time.monotonic() - started

    @staticmethod
    def _started(call: ToolCall, tool: Tool | None, step: int) -> Event:
        return {
            "type": "tool_started",
            "id": call.id,
            "step": step,
            "name": call.name,
            "label": tool.label if tool else call.name,
            "system": tool.system if tool else "Unavailable",
            "changes": bool(tool and tool.changes),
            "args": call.args,
        }

    @staticmethod
    def _finished(call: ToolCall, outcome: ToolOutcome, seconds: float) -> Event:
        return {
            "type": "tool_finished",
            "id": call.id,
            "status": outcome.status,
            "summary": outcome.summary,
            "result": outcome.data,
            "milliseconds": round(seconds * 1000),
        }
