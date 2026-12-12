"""Complete a linked YouTrack item after its GitHub pull request merges."""

import json
import os

from common import CANONICAL_TITLE, COMPLETE_ON_MERGE, ISSUE_URL, LINK, youtrack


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
    issue = youtrack(f"/api/issues/{issue_id}?fields=idReadable,customFields(name,value(name))")
    if issue["idReadable"].lower() != issue_id.lower():
        raise ValueError("Task identity mismatch")
    if any(
        field.get("name") == "Status" and (field.get("value") or {}).get("name") == "Closed" for field in issue.get("customFields") or []
    ):
        print(f"{issue_id} already Closed")
        return
    youtrack(
        f"/api/issues/{issue_id}?fields=idReadable",
        "POST",
        {"customFields": [{"name": "Status", "$type": "StateIssueCustomField", "value": {"name": "Closed"}}]},
    )
    print(f"{issue_id} marked Closed")


if __name__ == "__main__":
    if not os.environ.get("YOUTRACK_TOKEN"):
        raise SystemExit("YOUTRACK_TOKEN is not configured")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as event_file:
        complete(json.load(event_file))
