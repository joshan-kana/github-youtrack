"""Complete a linked YouTrack item after its GitHub pull request merges."""

import json
import os
import time
from urllib.error import HTTPError, URLError

from common import CANONICAL_TITLE, STATUS_SYNC_LABEL, ISSUE_URL, LINK, youtrack
from lifecycle import resolve_lifecycle

RETRY_DELAYS = (1, 2, 4)


def transient(error):
    """Retry network failures and HTTP statuses that may recover."""
    if isinstance(error, HTTPError):
        return error.code in (408, 429, 500, 502, 503, 504)
    return isinstance(error, (URLError, ConnectionError, TimeoutError))


def current_state(issue_id, lifecycle):
    """Read and verify the state, retrying transient failures."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            issue = youtrack(f"/api/issues/{issue_id}?fields=idReadable,customFields($type,name,value(id,name,isResolved))")
            if issue["idReadable"].lower() != issue_id.lower():
                raise ValueError("Task identity mismatch")
            return lifecycle.current(issue)
        except (URLError, ConnectionError, TimeoutError) as error:
            if not transient(error) or attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])


def complete(event):
    """Complete a labeled merge without overriding protected or resolved outcomes."""
    pr = event.get("pull_request") or {}
    if not pr.get("merged"):
        return
    if not STATUS_SYNC_LABEL:
        raise ValueError("status-sync-label is required for completion mode")
    if not any(label.get("name") == STATUS_SYNC_LABEL for label in pr.get("labels") or []):
        return
    title = CANONICAL_TITLE.match(pr.get("title") or "")
    body = LINK.fullmatch((pr.get("body") or "").strip())
    if not title or not body or title.group(1).lower() != body.group(1).lower():
        raise ValueError("The merged PR must have matching canonical issue title and URL")
    issue_id = body.group(1)
    if (pr.get("body") or "").strip() != ISSUE_URL + issue_id:
        raise ValueError("The PR body must contain only the canonical issue URL")

    lifecycle = resolve_lifecycle("completed")
    completed = lifecycle.states["completed"]["id"]
    for attempt in range(len(RETRY_DELAYS) + 1):
        state = current_state(issue_id, lifecycle)
        if state["id"] == completed:
            print(f"{issue_id} already completed")
            return
        if state["isResolved"]:
            raise ValueError(f"{issue_id} is already resolved as {state['name']!r}; refusing to change its outcome")
        if state["id"] in lifecycle.protected_ids:
            raise ValueError(f"{issue_id} is in protected state {state['name']!r}; manual completion is required")
        try:
            youtrack(f"/api/issues/{issue_id}?fields=idReadable", "POST", lifecycle.update("completed"))
            print(f"{issue_id} completed")
            return
        except (URLError, ConnectionError, TimeoutError) as error:
            if not transient(error) or attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])


if __name__ == "__main__":
    if not os.environ.get("YOUTRACK_TOKEN"):
        raise SystemExit("YOUTRACK_TOKEN is not configured")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as event_file:
        complete(json.load(event_file))
