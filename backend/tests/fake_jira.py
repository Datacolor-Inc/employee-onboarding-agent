"""A small stateful imitation of the Jira endpoints the connector uses."""

import json
import re

import httpx

CLOSED, OPEN = "done", "new"


class FakeJira:
    def __init__(self) -> None:
        self.issues: dict[str, dict] = {}
        self.search_lag = False
        self.fail: dict[tuple[str, str], int] = {}
        self.requests: list[httpx.Request] = []
        self.add("IT-1", ["onboarding", "H-10482", "demo-data"], "Done")

    def add(self, key: str, labels: list[str], status: str) -> None:
        self.issues[key] = {"labels": labels, "status": status, "comments": [], "summary": f"Ticket {key}"}

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle), base_url="https://example.atlassian.net", auth=("a@b.c", "t")
        )

    def _issue(self, key: str) -> dict:
        issue = self.issues[key]
        category = CLOSED if issue["status"] == "Done" else OPEN
        return {
            "key": key,
            "fields": {
                "summary": issue["summary"],
                "labels": issue["labels"],
                "status": {"name": issue["status"], "statusCategory": {"key": category}},
                "comment": {"comments": [{"body": body} for body in issue["comments"]]},
            },
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, method = request.url.path.removeprefix("/rest/api/3"), request.method
        for (fail_method, fragment), status in self.fail.items():
            if method == fail_method and fragment in path:
                return httpx.Response(status, json={"errorMessages": ["simulated"]})
        body = json.loads(request.content) if request.content else {}
        if path == "/search/jql":
            return self._search(request.url.params["jql"])
        if path == "/issue" and method == "POST":
            key = f"IT-{len(self.issues) + 1}"
            self.add(key, body["fields"]["labels"], "Open")
            self.issues[key]["summary"] = body["fields"]["summary"]
            return httpx.Response(201, json={"key": key})
        key, _, action = path.removeprefix("/issue/").partition("/")
        if key not in self.issues:
            return httpx.Response(404, json={})
        issue = self.issues[key]
        if action == "transitions" and method == "GET":
            target = "Reopened" if issue["status"] == "Done" else "Done"
            return httpx.Response(200, json={"transitions": [{"id": target, "name": target, "to": {"name": target}}]})
        if action == "transitions":
            issue["status"] = body["transition"]["id"]
            return httpx.Response(204)
        if action == "comment":
            issue["comments"].append(body["body"])
            return httpx.Response(201, json={})
        if method == "PUT":
            issue["labels"] += [op["add"] for op in body["update"]["labels"]]
            return httpx.Response(204)
        return httpx.Response(200, json=self._issue(key))

    def _search(self, jql: str) -> httpx.Response:
        wanted = re.findall(r'labels = "([^"]+)"', jql)
        excluded = re.findall(r'labels != "([^"]+)"', jql)
        keys = [
            key
            for key, issue in self.issues.items()
            if all(w in issue["labels"] for w in wanted)
            and not any(x in issue["labels"] for x in excluded)
            and not (self.search_lag and "poc-created" in issue["labels"])
        ]
        return httpx.Response(200, json={"issues": [{"key": key, "fields": {}} for key in keys]})
