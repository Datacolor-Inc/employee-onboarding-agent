"""Connectors for the mock systems. They use HTTP, as the real products would."""

from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.connectors.base import ConnectorError, request_json
from app.domain.models import CourseRecord, Hire, Inventory, Ticket

CLOSED_STATUSES = {"done", "closed", "resolved", "completed"}
Model = TypeVar("Model", bound=BaseModel)


def _parse[Model: BaseModel](model: type[Model], data: Any, system: str) -> Model:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise ConnectorError(system, f"The {system} system sent an incomplete record") from error


def _parse_list[Model: BaseModel](model: type[Model], data: Any, system: str) -> list[Model]:
    if not isinstance(data, list):
        raise ConnectorError(system, f"The {system} system sent an unexpected answer")
    return [_parse(model, item, system) for item in data]


def _same_person(found: str, wanted: str, system: str) -> None:
    if found != wanted:
        raise ConnectorError(system, f"The {system} system returned a record for a different employee")


class MockHR:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def list_hires(self) -> list[Hire]:
        return _parse_list(Hire, await request_json(self._client, "hr", "GET", "/hr/workers"), "hr")

    async def get_hire(self, employee_id: str) -> Hire:
        data = await request_json(self._client, "hr", "GET", f"/hr/workers/{employee_id}")
        hire = _parse(Hire, data, "hr")
        _same_person(hire.employee_id, employee_id, "hr")
        return hire


class MockIdentity:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get_inventory(self, employee_id: str) -> Inventory:
        data = await request_json(self._client, "identity", "GET", f"/identity/users/{employee_id}/access")
        inventory = _parse(Inventory, data, "identity")
        _same_person(inventory.employee_id, employee_id, "identity")
        return inventory


class MockTraining:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get_courses(self, employee_id: str) -> list[CourseRecord]:
        data = await request_json(self._client, "training", "GET", f"/training/learners/{employee_id}/courses")
        return _parse_list(CourseRecord, data, "training")


class MockTickets:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    @staticmethod
    def _ticket(data: Any) -> Ticket:
        if not isinstance(data, dict):
            raise ConnectorError("tickets", "The tickets system sent an unexpected answer")
        closed = str(data.get("status", "")).lower() in CLOSED_STATUSES
        return _parse(Ticket, {**data, "is_closed": closed}, "tickets")

    async def find(self, employee_id: str) -> Ticket | None:
        data = await request_json(self._client, "tickets", "GET", "/tickets", params={"employee_id": employee_id})
        if not isinstance(data, list):
            raise ConnectorError("tickets", "The tickets system sent an unexpected answer")
        return self._ticket(data[0]) if data else None

    async def reopen(self, ticket: Ticket, comment: str) -> Ticket:
        body = {"status": "Reopened", "comment": comment}
        return self._ticket(await request_json(self._client, "tickets", "PATCH", f"/tickets/{ticket.key}", json=body))

    async def create(self, employee_id: str, summary: str, comment: str) -> Ticket:
        body = {"employee_id": employee_id, "summary": summary, "comment": comment}
        return self._ticket(await request_json(self._client, "tickets", "POST", "/tickets", json=body))

    async def reset(self) -> None:
        """The mock database reset already restores tickets."""
