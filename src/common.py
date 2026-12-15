"""Shared GitHub and YouTrack API configuration."""

import json
import os
import re
import urllib.parse
import urllib.request

BASE = os.environ.get("YOUTRACK_URL", "").strip().rstrip("/")
url = urllib.parse.urlsplit(BASE)
if url.scheme not in ("http", "https") or not url.netloc or url.query or url.fragment or url.username or url.password:
    raise ValueError("YOUTRACK_URL must be a YouTrack HTTP(S) service URL without credentials or query")
PROJECT = os.environ["YOUTRACK_PROJECT"]
REPO = os.environ["GITHUB_REPOSITORY"]
if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", PROJECT):
    raise ValueError("Invalid YouTrack project key")
if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", REPO):
    raise ValueError("Invalid GitHub repository")

ISSUE_URL = BASE + "/issue/"
ISSUE_ID = rf"{re.escape(PROJECT)}-[1-9][0-9]*"
LINK = re.compile(rf"{re.escape(ISSUE_URL)}({ISSUE_ID})\b", re.IGNORECASE)
TITLE = re.compile(rf"\b({ISSUE_ID})\b", re.IGNORECASE)
CANONICAL_TITLE = re.compile(rf"^({ISSUE_ID}): ", re.IGNORECASE)
STATUS_SYNC_LABEL = os.environ.get("STATUS_SYNC_LABEL", "").strip()
STATUS_SYNC_MODE = os.environ.get("STATUS_SYNC_MODE", "opt-in").strip()


def status_sync_enabled(labels):
    """Determine whether the repository's synchronization label includes or excludes the PR."""
    if STATUS_SYNC_MODE not in ("opt-in", "opt-out"):
        raise ValueError("status-sync-mode must be opt-in or opt-out")
    if not STATUS_SYNC_LABEL:
        if STATUS_SYNC_MODE == "opt-out":
            raise ValueError("status-sync-label is required for opt-out mode")
        return False
    labeled = any(label.get("name") == STATUS_SYNC_LABEL for label in labels)
    return labeled if STATUS_SYNC_MODE == "opt-in" else not labeled


def youtrack(path, method="GET", data=None):
    """Send an authenticated JSON request to the YouTrack API."""
    request = urllib.request.Request(
        BASE + path,
        headers={
            "Authorization": "Bearer " + os.environ["YOUTRACK_TOKEN"],
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method=method,
        data=json.dumps(data).encode() if data is not None else None,
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def project_id():
    """Resolve the configured project without relying on a tenant-specific ID."""
    project = youtrack(f"/api/admin/projects/{urllib.parse.quote(PROJECT, safe='')}?fields=id,shortName")
    if project["shortName"].lower() != PROJECT.lower():
        raise ValueError(f"Expected project {PROJECT}")
    return project["id"]
