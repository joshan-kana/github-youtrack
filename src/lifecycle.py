"""Resolve a consumer's lifecycle roles from its YouTrack project schema."""

import os
import urllib.parse

from common import project_id, youtrack

ROLES = ("active", "review", "completed")


def pages(path, fields):
    """Read a complete YouTrack collection, including projects with many fields or states."""
    offset = 0
    while True:
        query = urllib.parse.urlencode({"fields": fields, "$top": 100, "$skip": offset})
        page = youtrack(path + "?" + query)
        if not isinstance(page, list):
            raise ValueError("Expected a YouTrack collection")
        yield from page
        if len(page) < 100:
            return
        offset += len(page)


class Lifecycle:
    def __init__(self, project, field_name, states):
        self.project = project
        self.field_name = field_name
        self.states = states

    def update(self, role):
        return {
            "customFields": [
                {
                    "name": self.field_name,
                    "$type": "StateIssueCustomField",
                    "value": {"id": self.states[role]["id"]},
                }
            ]
        }

    def current(self, issue):
        fields = [field for field in issue.get("customFields") or [] if field.get("name") == self.field_name]
        if any(field.get("$type") == "StateMachineIssueCustomField" for field in fields):
            raise ValueError("State-machine-controlled fields require explicit transition events; direct updates are unsupported")
        matches = [field for field in fields if field.get("$type") == "StateIssueCustomField"]
        if len(matches) != 1 or not isinstance(matches[0].get("value"), dict):
            raise ValueError(f"Issue has no readable state value in field {self.field_name!r}")
        value = matches[0]["value"]
        if not value.get("id") or not isinstance(value.get("isResolved"), bool):
            raise ValueError(f"Issue state in {self.field_name!r} lacks identity or resolution metadata")
        return value


def resolve_lifecycle():
    """Match explicit role names to unarchived states in exactly one state field."""
    configured = {}
    for role in ROLES:
        name = os.environ.get(f"YOUTRACK_{role.upper()}_STATE", "").strip()
        if not name:
            raise ValueError(f"YOUTRACK_{role.upper()}_STATE must be configured")
        configured[role] = name
    if len(set(configured.values())) != len(configured):
        raise ValueError("Active, review, and completed states must be distinct")

    project_key = project_id()
    project = urllib.parse.quote(project_key, safe="")
    fields = list(
        pages(
            f"/api/admin/projects/{project}/customFields",
            "id,field(name,fieldType(valueType,isMultiValue))",
        )
    )
    candidates = [
        field
        for field in fields
        if ((field.get("field") or {}).get("fieldType") or {}).get("valueType") == "state"
        and not ((field.get("field") or {}).get("fieldType") or {}).get("isMultiValue")
    ]
    requested = os.environ.get("YOUTRACK_STATE_FIELD", "").strip()
    if requested:
        candidates = [field for field in candidates if field["field"]["name"] == requested]
    if len(candidates) != 1:
        raise ValueError(
            f"Expected exactly one YouTrack state field (found {len(candidates)}); "
            "configure state-field when the project has multiple state fields"
        )
    field = candidates[0]
    detail = youtrack(
        f"/api/admin/projects/{project}/customFields/{urllib.parse.quote(field['id'], safe='')}"
        "?fields=bundle(id)"
    )
    bundle_id = (detail.get("bundle") or {}).get("id")
    if not bundle_id:
        raise ValueError(f"State field {field['field']['name']!r} has no state bundle")
    states = list(
        pages(
            "/api/admin/customFieldSettings/bundles/state/"
            + urllib.parse.quote(bundle_id, safe="")
            + "/values",
            "id,name,isResolved,archived",
        )
    )
    result = {}
    for role, name in configured.items():
        matches = [state for state in states if state.get("name") == name and not state.get("archived")]
        if len(matches) != 1 or not matches[0].get("id"):
            raise ValueError(f"Configured {role} state {name!r} is missing, archived, or ambiguous")
        resolved = matches[0].get("isResolved")
        if not isinstance(resolved, bool) or resolved != (role == "completed"):
            raise ValueError(f"Configured {role} state {name!r} has an incompatible resolution flag")
        result[role] = matches[0]
    return Lifecycle(project_key, field["field"]["name"], result)
