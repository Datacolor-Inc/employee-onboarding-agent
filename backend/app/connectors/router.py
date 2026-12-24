"""Chooses between real Jira and the mock service desk, and applies the demo outage switch to both."""

from typing import Literal

from app.connectors.base import ConnectorError, TicketConnector
from app.domain.models import Ticket
from app.mocks.api import Outages

Backend = Literal["jira", "mock"]


class TicketRouter:
    def __init__(self, mock: TicketConnector, jira: TicketConnector | None, backend: Backend, outages: Outages) -> None:
        self._connectors: dict[str, TicketConnector] = {"mock": mock}
        if jira is not None:
            self._connectors["jira"] = jira
        self._outages = outages
        self._default: Backend = backend if backend in self._connectors else "mock"
        self.backend: Backend = self._default

    @property
    def available(self) -> list[str]:
        return sorted(self._connectors)

    def use(self, backend: Backend) -> None:
        if backend not in self._connectors:
            raise ValueError(f"The {backend} ticket system is not configured")
        self.backend = backend

    def _active(self) -> TicketConnector:
        if self._outages.is_down("tickets"):
            raise ConnectorError("tickets", "The tickets system is not responding")
        return self._connectors[self.backend]

    async def find(self, employee_id: str) -> Ticket | None:
        return await self._active().find(employee_id)

    async def reopen(self, ticket: Ticket, comment: str) -> Ticket:
        return await self._active().reopen(ticket, comment)

    async def create(self, employee_id: str, summary: str, comment: str) -> Ticket:
        return await self._active().create(employee_id, summary, comment)

    async def reset(self) -> None:
        for connector in self._connectors.values():
            await connector.reset()
