"""Complete a linked YouTrack item after its GitHub pull request merges."""

import json
import os
import time
from urllib.error import HTTPError, URLError

from common import CANONICAL_TITLE, COMPLETE_ON_MERGE, ISSUE_URL, LINK, youtrack

RETRY_DELAYS = (1, 2, 4)


def transient(error):
    """Retry network failures and HTTP statuses that may recover."""
    if isinstance(error, HTTPError):
        return error.code in (408, 429, 500, 502, 503, 504)
    return isinstance(error, (URLError, ConnectionError, TimeoutError))


def is_closed(issue_id):
    """Read and verify the task status, retrying transient read failures."""
    attempt = 0
    while True:
        try:
            issue = youtrack(f"/api/issues/{issue_id}?fields=idReadable,customFields(name,value(name))")
            if issue["idReadable"].lower() != issue_id.lower():
                raise ValueError("Task identity mismatch")
            return any(
                field.get("name") == "Status" and (field.get("value") or {}).get("name") == "Closed"
                for field in issue.get("customFields") or []
            )
        except (URLError, ConnectionError, TimeoutError) as error:
            if not transient(error) or attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])
            attempt += 1


def complete(event):
    """Complete an explicitly linked and labeled merged pull request."""
    pr = event.get("pull_request") or {}
    if not pr.get("merged"):
        return
    if not any(label.get("name") == COMPLETE_ON_MERGE for label in pr.get("labels") or []):
        return
    title = CANONICAL_TITLE.match(pr.get("title") or "")
    body = LINK.fullmatch((pr.get("body") or "").strip())
    if not title or not body or title.group(1).lower() != body.group(1).lower():
        raise ValueError("The merged PR must have matching canonical issue title and URL")
    issue_id = body.group(1)
    if (pr.get("body") or "").strip() != ISSUE_URL + issue_id:
        raise ValueError("The PR body must contain only the canonical issue URL")
    if is_closed(issue_id):
        print(f"{issue_id} already Closed")
        return
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            youtrack(
                f"/api/issues/{issue_id}?fields=idReadable",
                "POST",
                {"customFields": [{"name": "Status", "$type": "StateIssueCustomField", "value": {"name": "Closed"}}]},
            )
            print(f"{issue_id} marked Closed")
            return
        except (URLError, ConnectionError, TimeoutError) as error:
            if not transient(error):
                raise
            if is_closed(issue_id):
                print(f"{issue_id} already Closed")
                return
            if attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])


if __name__ == "__main__":
    if not os.environ.get("YOUTRACK_TOKEN"):
        raise SystemExit("YOUTRACK_TOKEN is not configured")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as event_file:
        complete(json.load(event_file))
