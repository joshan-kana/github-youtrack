#!/usr/bin/env python3
"""Associate a GitHub pull request with its YouTrack task."""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

from common import (
    STATUS_SYNC_LABEL,
    ISSUE_URL,
    LINK,
    PROJECT,
    REPO,
    TITLE,
    project_id,
    status_sync_enabled,
    youtrack,
)
from lifecycle import resolve_lifecycle

REVIEW_LINK = re.compile(rf"(?m)^- \[PR #(\d+)\]\({re.escape('https://github.com/' + REPO + '/pull/')}\1\)$")


def github(*args):
    """Read the configured pull request fields through the GitHub CLI."""
    return json.loads(
        subprocess.check_output(
            [
                "gh",
                "pr",
                "view",
                os.environ["PR_NUMBER"],
                "--repo",
                REPO,
                "--json",
                *args,
            ]
        )
    )


def review_section(description):
    """Locate the PR backlinks within the Code reviews section."""
    heading = re.search(r"(?m)^## Code reviews$", description)
    if not heading:
        return None
    following = re.search(r"(?m)^#{1,6} ", description[heading.end() :])
    return heading.end(), heading.end() + following.start() if following else len(description)


def existing_issue(number, source):
    """Recover the linked issue only when the backlink is unambiguous."""
    backlink = f"- [PR #{number}]({source})"
    offset = 0
    matches = []
    while True:
        query = urllib.parse.urlencode(
            {
                "query": f"project: {PROJECT} description: {{{source}}}",
                "fields": "idReadable,description",
                "$top": 100,
                "$skip": offset,
            }
        )
        issues = youtrack("/api/issues?" + query)
        for issue in issues:
            if backlink not in (issue.get("description") or "").splitlines():
                continue
            matches.append(issue["idReadable"])
        if len(issues) < 100:
            break
        offset += len(issues)
    if len(matches) > 1:
        raise ValueError("Multiple YouTrack issues link this PR; restore its canonical issue URL in the PR body")
    return matches[0] if matches else None


def preserve_description(issue_id, source, original):
    """Save a prior PR description as a YouTrack comment once."""
    content = LINK.sub("", original).strip()
    if not content:
        return
    marker = "Original PR description from " + source
    query = urllib.parse.urlencode({"fields": "text", "$top": 100})
    comments = youtrack(f"/api/issues/{issue_id}/comments?{query}")
    if not any(marker in (comment.get("text") or "") for comment in comments):
        youtrack(f"/api/issues/{issue_id}/comments?fields=id", "POST", {"text": marker + "\n\n" + content})


def link_review(issue_id, number, source, generated_description=None):
    """Synchronize the review backlink and its optional generated description."""
    issue = youtrack(f"/api/issues/{issue_id}?fields=description")
    original = issue.get("description") or ""
    description = original
    backlink = f"- [PR #{number}]({source})"
    if backlink not in description.splitlines():
        section = review_section(description)
        if not section:
            prefix = description.rstrip()
            description = (prefix + "\n\n" if prefix else "") + "## Code reviews\n\n" + backlink
        else:
            start, end = section
            reviews = list(REVIEW_LINK.finditer(description, start, end))
            position = reviews[-1].end() if reviews else start
            description = description[:position] + ("\n" if reviews else "\n\n") + backlink + description[position:]

    if generated_description is not None:
        start = f"<!-- generated-pr-description:{number} -->"
        end = f"<!-- /generated-pr-description:{number} -->"
        report = f"{start}\n\n{generated_description.strip()}\n\n{end}"
        if start in description or end in description:
            before, opening, remainder = description.partition(start)
            _, closing, after = remainder.partition(end)
            if not opening or not closing or description.count(start) != 1 or description.count(end) != 1:
                raise ValueError("Invalid generated description markers")
            description = before + report + after
        else:
            description = report + "\n\n" + description

    if description != original:
        youtrack(f"/api/issues/{issue_id}?fields=idReadable", "POST", {"description": description})


def sync_review_status(issue_id, is_draft, lifecycle):
    """Move only between the project's active and review states, when configured."""
    if "review" not in lifecycle.states:
        return
    issue = youtrack(f"/api/issues/{issue_id}?fields=customFields($type,name,value(id,name,isResolved))")
    fields = [field for field in issue.get("customFields") or [] if field.get("name") == lifecycle.field_name]
    if len(fields) != 1:
        print(f"Review state sync skipped for {issue_id}: state field unavailable")
        return
    if fields[0].get("$type") != "StateIssueCustomField":
        print(f"Review state sync skipped for {issue_id}: field does not support direct state updates")
        return
    if fields[0].get("value") is None:
        print(f"Review state sync skipped for {issue_id}: state has no value")
        return
    current = lifecycle.current(issue)
    previous, target = ("review", "active") if is_draft else ("active", "review")
    if current["id"] != lifecycle.states[previous]["id"]:
        return
    youtrack(f"/api/issues/{issue_id}?fields=idReadable", "POST", lifecycle.update(target))


def link(number, add_label=False, suggested_summary=None, review_event=None, generated_description=None):
    """Associate a PR with its issue and synchronize review metadata."""
    if add_label and not STATUS_SYNC_LABEL:
        raise ValueError("status-sync-label is required to add the label")
    os.environ["PR_NUMBER"] = str(number)
    pr = github("title,body,isDraft,url,labels")
    labels = pr["labels"] + ([{"name": STATUS_SYNC_LABEL}] if add_label else [])
    sync_status = status_sync_enabled(labels)
    lifecycle = resolve_lifecycle("active") if sync_status else None
    source = pr["url"]
    body = pr.get("body") or ""
    linked = LINK.search(body)
    titled = TITLE.search(pr["title"])
    issue_id = (linked.group(1) if linked else None) or (titled.group(1) if titled else None) or existing_issue(number, source)

    if not issue_id:
        description = body.strip()
        if description:
            description += "\n\n"
        payload = {
            "project": {"id": lifecycle.project if lifecycle else project_id()},
            "summary": suggested_summary or pr["title"],
            "description": description + f"## Code reviews\n\n- [PR #{number}]({source})",
        }
        if lifecycle:
            state = "active" if pr["isDraft"] or "review" not in lifecycle.states else "review"
            payload.update(lifecycle.update(state))
        issue = youtrack("/api/issues?fields=idReadable,summary", "POST", payload)
        issue_id = issue["idReadable"]
        body = ""
    else:
        issue = youtrack(f"/api/issues/{issue_id}?fields=idReadable,summary")
    if issue["idReadable"].lower() != issue_id.lower():
        raise ValueError("Task identity mismatch")
    issue_id = issue["idReadable"]

    link_review(issue_id, number, source, generated_description)
    if review_event and sync_status:
        sync_review_status(issue_id, pr["isDraft"], lifecycle)
    title = issue_id + ": " + " ".join(issue["summary"].split())
    if titled and titled.group(1).lower() == issue_id.lower():
        _, separator, subtitle = pr["title"].partition(" · ")
        if separator and not title.endswith(" · " + subtitle):
            title += separator + subtitle
    title = title[:256]
    url = ISSUE_URL + issue_id
    changes = []
    if pr["title"] != title:
        changes.extend(["--title", title])
    if body.strip() != url:
        preserve_description(issue_id, source, body)
        changes.extend(["--body", url])
    if add_label:
        changes.extend(["--add-label", STATUS_SYNC_LABEL])
    if changes:
        subprocess.run(
            [
                "gh",
                "pr",
                "edit",
                str(number),
                "--repo",
                REPO,
                *changes,
            ],
            check=True,
        )
    print(issue_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int)
    parser.add_argument("--add-status-sync-label", action="store_true")
    parser.add_argument("--summary")
    parser.add_argument("--description", help="Markdown description, or - to read from stdin")
    parser.add_argument("--description-file", help="Path to a Markdown description")
    parser.add_argument(
        "--review-event",
        choices=("opened", "reopened", "labeled", "unlabeled", "ready_for_review", "converted_to_draft"),
    )
    args = parser.parse_args()
    if not os.environ.get("YOUTRACK_TOKEN"):
        raise SystemExit("YOUTRACK_TOKEN is not configured")
    if args.description is not None and args.description_file is not None:
        parser.error("Choose --description or --description-file")
    description = sys.stdin.read() if args.description == "-" else args.description
    if args.description_file is not None:
        with open(args.description_file, encoding="utf-8") as report:
            description = report.read()
    link(args.number, args.add_status_sync_label, args.summary, args.review_event, description)
