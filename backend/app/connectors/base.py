"""Connector contracts and the shared HTTP client. Swap a connector to swap the system behind it."""

import re
from typing import Any, Protocol

import httpx

from app.domain.models import CourseRecord, Hire, Inventory, Ticket

EMPLOYEE_ID = re.compile(r"H-\d{5}")


class ConnectorError(Exception):
    """A system did not give a usable answer. Never read this as 'nothing found'."""

    def __init__(self, system: str, message: str, *, not_applied: bool = False) -> None:
        super().__init__(message)
        self.system = system
        self.not_applied = not_applied  # True only when a change certainly did not happen
        self.logged = False  # True once the evidence log has it


class NotFoundError(ConnectorError):
    """The system answered, and the record does not exist."""


def valid_employee_id(value: str) -> str:
    cleaned = (value or "").strip().upper()
    if not EMPLOYEE_ID.fullmatch(cleaned):
        raise ValueError("Employee IDs look like H-10482")
    return cleaned


class HRConnector(Protocol):
    async def list_hires(self) -> list[Hire]: ...
    async def get_hire(self, employee_id: str) -> Hire: ...


class IdentityConnector(Protocol):
    async def get_inventory(self, employee_id: str) -> Inventory: ...


class TrainingConnector(Protocol):
    async def get_courses(self, employee_id: str) -> list[CourseRecord]: ...


class TicketConnector(Protocol):
    async def find(self, employee_id: str) -> Ticket | None: ...
    async def reopen(self, ticket: Ticket, comment: str) -> Ticket: ...
    async def create(self, employee_id: str, summary: str, comment: str) -> Ticket: ...
    async def reset(self) -> None: ...


async def request_json(client: httpx.AsyncClient, system: str, method: str, path: str, **kwargs: Any) -> Any:
    """Send a request and turn every failure into a ConnectorError."""
    try:
        response = await client.request(method, path, **kwargs)
    except httpx.TimeoutException as error:
        raise ConnectorError(system, f"The {system} system timed out") from error
    except httpx.ConnectError as error:
        raise ConnectorError(system, f"The {system} system could not be reached", not_applied=True) from error
    except httpx.HTTPError as error:
        raise ConnectorError(system, f"The {system} system could not be reached") from error
    if response.status_code == 404:
        raise NotFoundError(system, f"No matching record in the {system} system")
    if response.is_error:
        raise ConnectorError(
            system,
            f"The {system} system returned an error ({response.status_code})",
            not_applied=response.is_client_error,
        )
    if response.status_code == 204 or not response.content:
        return None
    try:
        return response.json()
    except ValueError as error:
        raise ConnectorError(system, f"The {system} system sent an unreadable answer") from error
