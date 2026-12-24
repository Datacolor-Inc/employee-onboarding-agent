"""A scripted stand-in for the language model. Each step is what the model would reply."""

import asyncio

from app.agent.llm import ModelError, ModelTurn, TextDelta, ToolCall


def call(name: str, call_id: str | None = None, **args) -> ToolCall:
    return ToolCall(call_id or f"{name}-{sorted(args.items())}", name, args)


class ScriptedModel:
    def __init__(self, *steps) -> None:
        self.steps = list(steps)
        self.histories: list[list] = []
        self.tools: list[list[str]] = []
        self.systems: list[str] = []
        self.gate: asyncio.Event | None = None

    def user_message(self, text):
        return ("user", text)

    def tool_results(self, results):
        return ("tools", [(c.name, result) for c, result in results])

    async def stream(self, system, history, tools):
        self.systems.append(system)
        self.histories.append(list(history))
        self.tools.append([tool["name"] for tool in tools])
        if self.gate:
            await self.gate.wait()
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str):
            for word in step.split(" "):
                yield TextDelta(word + " ")
            yield ModelTurn(message=("model", step), text=step)
        else:
            yield ModelTurn(message=("model", step), calls=step)


__all__ = ["ModelError", "ScriptedModel", "call"]
