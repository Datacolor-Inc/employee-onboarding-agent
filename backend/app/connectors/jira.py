"""Jira Cloud connector. Finds tickets by the employee ID label and uses the project's own workflow."""

import time
from typing import Any
from urllib.parse import quote

import httpx

from app.connectors.base import ConnectorError, NotFoundError, request_json, valid_employee_id
from app.domain.models import Ticket

SYSTEM = "tickets"
ARCHIVED_LABEL = "poc-archived"
CREATED_LABEL = "poc-created"
DEMO_LABEL = "demo-data"
SETUP_LABEL = "onboarding"
AGENT_MARK = "[Onboarding agent]"
CLOSING_COMMENT = "Access set up. Closing this ticket."
SEARCH_CATCH_UP_SECONDS = 60
FIELDS = "summary,status,labels,comment"


def to_document(text: str) -> dict:
    """Convert plain text to the document format Jira requires."""
    paragraphs = [p for p in text.split("\n") if p.strip()]
    return {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs],
    }


def to_text(node: Any) -> str:
    """Flatten a Jira document to plain text."""
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return str(node.get("text", ""))
    parts = [to_text(child) for child in node.get("content") or []]
    return (" " if node.get("type") == "doc" else "").join(parts).strip()


class JiraTickets:
    def __init__(self, client: httpx.AsyncClient, project_key: str) -> None:
        self._client = client
        self._project = project_key
        # Jira search can lag behind a new ticket, so remember what this app created.
        self._created: dict[str, str] = {}
        # Creates that Jira never confirmed. They may still have happened.
        self._unconfirmed: dict[str, float] = {}

    @staticmethod
    def build_client(base_url: str, email: str, token: str, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base_url.rstrip("/"), auth=(email, token), timeout=timeout, headers={"Accept": "application/json"}
        )

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        return await request_json(self._client, SYSTEM, method, f"/rest/api/3{path}", **kwargs)

    @staticmethod
    def _labels(issue: Any) -> list[str]:
        """An answer without labels is a broken answer, not a ticket for somebody else."""
        try:
            labels = issue["fields"]["labels"]
        except (KeyError, TypeError) as error:
            raise ConnectorError(SYSTEM, "Jira sent an incomplete ticket") from error
        if not isinstance(labels, list):
            raise ConnectorError(SYSTEM, "Jira sent an incomplete ticket")
        return labels

    def _ticket(self, issue: Any, employee_id: str) -> Ticket:
        try:
            fields = issue["fields"]
            status = fields["status"]
            comments = (fields.get("comment") or {}).get("comments") or []
            return Ticket(
                key=issue["key"],
                employee_id=employee_id if employee_id in self._labels(issue) else "",
                summary=fields["summary"],
                status=status["name"],
                is_closed=status["statusCategory"]["key"] == "done",
                url=f"{str(self._client.base_url).rstrip('/')}/browse/{issue['key']}",
                latest_comment=to_text(comments[-1].get("body")) if comments else None,
            )
        except (KeyError, TypeError, AttributeError) as error:
            raise ConnectorError(SYSTEM, "Jira sent an incomplete ticket") from error

    async def _get(self, key: str, employee_id: str) -> Ticket:
        issue = await self._call("GET", f"/issue/{quote(key, safe='')}", params={"fields": FIELDS})
        return self._ticket(issue, employee_id)

    async def _search(self, jql: str) -> list[str]:
        data = await self._call("GET", "/search/jql", params={"jql": jql, "fields": "labels", "maxResults": 20})
        try:
            return [issue["key"] for issue in data["issues"]]
        except (KeyError, TypeError) as error:
            raise ConnectorError(SYSTEM, "Jira sent an unexpected search answer") from error

    async def find(self, employee_id: str) -> Ticket | None:
        employee_id = valid_employee_id(employee_id)
        if key := self._created.get(employee_id):
            return await self._get(key, employee_id)
        keys = await self._search(
            f'project = "{self._project}" AND labels = "{employee_id}" AND labels = "{SETUP_LABEL}" '
            f'AND labels != "{ARCHIVED_LABEL}" ORDER BY created DESC'
        )
        # Read the tickets themselves: search results can show an old status or label.
        tickets = []
        for key in keys:
            issue = await self._call("GET", f"/issue/{quote(key, safe='')}", params={"fields": FIELDS})
            labels = self._labels(issue)
            if {employee_id, SETUP_LABEL} <= set(labels) and ARCHIVED_LABEL not in labels:
                tickets.append(self._ticket(issue, employee_id))
        if tickets:
            self._unconfirmed.pop(employee_id, None)
            # An open ticket already covers the person. Otherwise use the most recent one.
            return next((t for t in tickets if not t.is_closed), tickets[0])
        started = self._unconfirmed.get(employee_id)
        if started is not None and time.monotonic() - started < SEARCH_CATCH_UP_SECONDS:
            raise ConnectorError(SYSTEM, "Jira has not confirmed an earlier new ticket. Try again in a minute")
        return None

    async def _move(self, key: str, target: str) -> None:
        data = await self._call("GET", f"/issue/{key}/transitions")
        options = (data or {}).get("transitions") or []
        choice = next((t for t in options if t.get("to", {}).get("name", "").lower() == target.lower()), None)
        if choice is None:
            raise ConnectorError(SYSTEM, f"Jira does not allow {key} to move to {target}")
        await self._call("POST", f"/issue/{key}/transitions", json={"transition": {"id": choice["id"]}})

    async def _comment(self, key: str, text: str) -> None:
        await self._call("POST", f"/issue/{key}/comment", json={"body": to_document(text)})

    async def reopen(self, ticket: Ticket, comment: str) -> Ticket:
        # Comment first: if Jira fails between the two steps, a retry still finds a closed ticket and finishes the job.
        current = await self._get(ticket.key, ticket.employee_id)
        verified_line = to_text(to_document(comment.splitlines()[-1]))  # the same facts, even if the AI reworded it
        if not (current.latest_comment or "").endswith(verified_line):
            await self._comment(ticket.key, comment)
        await self._move(ticket.key, "Reopened")
        return await self._get(ticket.key, ticket.employee_id)

    async def create(self, employee_id: str, summary: str, comment: str) -> Ticket:
        employee_id = valid_employee_id(employee_id)
        fields = {
            "project": {"key": self._project},
            "issuetype": {"name": "Task"},
            "summary": summary,
            "description": to_document(comment),
            "labels": [SETUP_LABEL, employee_id, DEMO_LABEL, CREATED_LABEL],
        }
        self._unconfirmed[employee_id] = time.monotonic()
        try:
            issue = await self._call("POST", "/issue", json={"fields": fields})
        except ConnectorError as error:
            if error.not_applied:
                del self._unconfirmed[employee_id]
            raise
        key = issue.get("key") if isinstance(issue, dict) else None
        if not key:
            raise ConnectorError(SYSTEM, "Jira did not confirm the new ticket")
        self._created[employee_id] = key
        del self._unconfirmed[employee_id]
        return await self._get(key, employee_id)

    async def reset(self) -> None:
        """Close demo tickets again and archive the ones this app created. Nothing is deleted."""
        scope = f'project = "{self._project}" AND labels = "{DEMO_LABEL}" AND labels != "{ARCHIVED_LABEL}"'
        keys = dict.fromkeys([*await self._search(scope), *self._created.values()])
        for key in keys:
            try:
                issue = await self._call("GET", f"/issue/{key}", params={"fields": FIELDS})
            except NotFoundError:
                continue
            labels = self._labels(issue)
            if DEMO_LABEL not in labels:
                continue
            ticket = self._ticket(issue, "")
            if (ticket.latest_comment or "").startswith(AGENT_MARK) and CREATED_LABEL not in labels:
                # Put back IT's closing note, so the next run starts from the same story.
                await self._comment(key, CLOSING_COMMENT)
            if not ticket.is_closed:
                await self._move(key, "Done")
            if CREATED_LABEL in labels and ARCHIVED_LABEL not in labels:
                update = {"update": {"labels": [{"add": ARCHIVED_LABEL}]}}
                await self._call("PUT", f"/issue/{key}", json=update)
        self._created.clear()
        self._unconfirmed.clear()
