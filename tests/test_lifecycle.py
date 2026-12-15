"""Exercise real lifecycle resolution and transition code against independent project schemas."""

import os
import subprocess
import sys
import unittest
import urllib.parse
from urllib.error import HTTPError, URLError
from pathlib import Path
from unittest.mock import patch

os.environ["YOUTRACK_URL"] = "https://tasks.example.test/youtrack"
os.environ["YOUTRACK_PROJECT"] = "TUNE"
os.environ["GITHUB_REPOSITORY"] = "example/repository"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import common
import complete
import lifecycle
import link


class Project:
    def __init__(self, field="Pipeline", active="Working", review="Verifying", completed="Delivered"):
        self.field = field
        self.active = active
        self.review = review
        self.completed = completed
        self.states = [
            {"id": "state-1", "name": active, "isResolved": False, "archived": False},
            {"id": "state-2", "name": review, "isResolved": False, "archived": False},
            {"id": "state-3", "name": completed, "isResolved": True, "archived": False},
            {"id": "state-4", "name": "Abandoned", "isResolved": True, "archived": False},
            {"id": "state-5", "name": "Paused", "isResolved": False, "archived": False},
        ]
        self.project_fields = [
            {"id": "field-1", "field": {"name": "Urgency", "fieldType": {"valueType": "enum", "isMultiValue": False}}},
            {"id": "field-2", "field": {"name": field, "fieldType": {"valueType": "state", "isMultiValue": False}}},
        ]
        self.issue_id = "TUNE-17"
        self.state_id = "state-1"
        self.summary = "Make something useful"
        self.description = ""
        self.writes = []

    def current(self):
        state = next(value for value in self.states if value["id"] == self.state_id)
        return {
            "idReadable": self.issue_id,
            "summary": self.summary,
            "description": self.description,
            "customFields": [{"name": self.field, "$type": "StateIssueCustomField", "value": dict(state)}],
        }

    def api(self, path, method="GET", data=None):
        endpoint = urllib.parse.urlsplit(path)
        query = urllib.parse.parse_qs(endpoint.query)
        skip = int(query.get("$skip", [0])[0])
        top = int(query.get("$top", [100])[0])
        if endpoint.path == "/api/admin/projects/0-2/customFields":
            return self.project_fields[skip : skip + top]
        if endpoint.path.startswith("/api/admin/projects/0-2/customFields/"):
            return {"bundle": {"id": "bundle-8"}}
        if endpoint.path == "/api/admin/customFieldSettings/bundles/state/bundle-8/values":
            return self.states[skip : skip + top]
        if endpoint.path == "/api/issues" and method == "GET":
            return []
        if endpoint.path == "/api/issues" and method == "POST":
            self.writes.append(("create", data))
            self.summary = data["summary"]
            self.description = data["description"]
            self.state_id = data["customFields"][0]["value"]["id"]
            return {"idReadable": self.issue_id}
        if endpoint.path == f"/api/issues/{self.issue_id}":
            if method == "POST":
                self.writes.append(("update", data))
                if "customFields" in data:
                    field = data["customFields"][0]
                    if field["name"] != self.field or field["$type"] != "StateIssueCustomField":
                        raise AssertionError("Wrong field or type")
                    self.state_id = field["value"]["id"]
                if "description" in data:
                    self.description = data["description"]
            return self.current()
        if endpoint.path == f"/api/issues/{self.issue_id}/comments":
            return []
        raise AssertionError(f"Unexpected API operation: {method} {path}")


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.environment = patch.dict(
            os.environ,
            {
                "YOUTRACK_ACTIVE_STATE": self.project.active,
                "YOUTRACK_REVIEW_STATE": self.project.review,
                "YOUTRACK_COMPLETED_STATE": self.project.completed,
                "YOUTRACK_STATE_FIELD": "",
                "COMPLETE_ON_MERGE_LABEL": "complete-issue-on-merge",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        for target, replacement in (
            ("lifecycle.project_id", lambda: "0-2"),
            ("lifecycle.youtrack", lambda *args, **kwargs: self.project.api(*args, **kwargs)),
            ("link.youtrack", lambda *args, **kwargs: self.project.api(*args, **kwargs)),
            ("complete.youtrack", lambda *args, **kwargs: self.project.api(*args, **kwargs)),
        ):
            patcher = patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def event(self):
        return {
            "pull_request": {
                "merged": True,
                "title": self.project.issue_id + ": " + self.project.summary,
                "body": common.ISSUE_URL + self.project.issue_id,
                "labels": [{"name": common.COMPLETE_ON_MERGE}],
            }
        }

    def test_project_agnostic_names_and_field_resolve_to_ids(self):
        resolved = lifecycle.resolve_lifecycle()
        self.assertEqual(resolved.field_name, "Pipeline")
        self.assertEqual(resolved.update("review"), {
            "customFields": [{"name": "Pipeline", "$type": "StateIssueCustomField", "value": {"id": "state-2"}}]
        })

    def test_different_project_vocabulary(self):
        self.project = Project(field="State of Work", active="Ongoing", review="Inspection", completed="Fixed")
        with patch.dict(os.environ, {
            "YOUTRACK_ACTIVE_STATE": "Ongoing", "YOUTRACK_REVIEW_STATE": "Inspection", "YOUTRACK_COMPLETED_STATE": "Fixed"
        }):
            result = lifecycle.resolve_lifecycle()
            self.assertEqual(result.field_name, "State of Work")
            self.assertEqual(result.states["completed"]["name"], "Fixed")

    def test_multiple_state_fields_require_explicit_selection(self):
        self.project.project_fields.append({"id": "field-3", "field": {"name": "Release gate", "fieldType": {"valueType": "state", "isMultiValue": False}}})
        with self.assertRaisesRegex(ValueError, "configure state-field"):
            lifecycle.resolve_lifecycle()
        with patch.dict(os.environ, {"YOUTRACK_STATE_FIELD": "Pipeline"}):
            self.assertEqual(lifecycle.resolve_lifecycle().field_name, "Pipeline")

    def test_unknown_field_fails(self):
        with patch.dict(os.environ, {"YOUTRACK_STATE_FIELD": "Unknown"}):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                lifecycle.resolve_lifecycle()

    def test_missing_wrong_or_archived_state_fails(self):
        for state in ("Missing", "Abandoned"):
            with self.subTest(state=state), patch.dict(os.environ, {"YOUTRACK_ACTIVE_STATE": state}):
                with self.assertRaisesRegex(ValueError, "missing|incompatible"):
                    lifecycle.resolve_lifecycle()
        self.project.states[0]["archived"] = True
        with self.assertRaisesRegex(ValueError, "archived"):
            lifecycle.resolve_lifecycle()

    def test_resolved_flag_is_required_for_completed_only(self):
        self.project.states[2]["isResolved"] = False
        with self.assertRaisesRegex(ValueError, "resolution flag"):
            lifecycle.resolve_lifecycle()
        self.project.states[2]["isResolved"] = True
        self.project.states[1]["isResolved"] = True
        with self.assertRaisesRegex(ValueError, "resolution flag"):
            lifecycle.resolve_lifecycle()

    def test_duplicate_roles_fail(self):
        with patch.dict(os.environ, {"YOUTRACK_REVIEW_STATE": "Working"}):
            with self.assertRaisesRegex(ValueError, "distinct"):
                lifecycle.resolve_lifecycle()

    def test_configuration_is_required(self):
        with patch.dict(os.environ, {"YOUTRACK_ACTIVE_STATE": ""}):
            with self.assertRaisesRegex(ValueError, "YOUTRACK_ACTIVE_STATE"):
                lifecycle.resolve_lifecycle()

    def test_pagination_for_fields_and_states(self):
        extra = [{"id": f"x-{i}", "field": {"name": f"Extra {i}", "fieldType": {"valueType": "enum", "isMultiValue": False}}} for i in range(120)]
        self.project.project_fields = extra + self.project.project_fields
        self.project.states.extend({"id": f"extra-{i}", "name": f"Other {i}", "isResolved": False, "archived": False} for i in range(120))
        self.assertEqual(lifecycle.resolve_lifecycle().states["completed"]["id"], "state-3")

    def test_create_draft_and_ready_tasks_in_expected_states(self):
        for draft, expected in ((True, "state-1"), (False, "state-2")):
            with self.subTest(draft=draft):
                self.project.writes.clear()
                pr = {"title": "Make something useful", "body": "", "isDraft": draft, "url": "https://github.com/example/repository/pull/4", "labels": []}
                with patch("link.github", return_value=pr), patch("link.subprocess.run") as run:
                    link.link(4)
                self.assertEqual(self.project.writes[0][0], "create")
                self.assertEqual(self.project.writes[0][1]["customFields"][0]["value"]["id"], expected)
                self.assertEqual(self.project.state_id, expected)
                self.assertIn("--body", run.call_args.args[0])

    def test_draft_ready_transitions_are_bounded(self):
        resolved = lifecycle.resolve_lifecycle()
        link.sync_review_status(self.project.issue_id, False, resolved)
        self.assertEqual(self.project.state_id, "state-2")
        link.sync_review_status(self.project.issue_id, True, resolved)
        self.assertEqual(self.project.state_id, "state-1")
        self.project.state_id = "state-5"
        writes = len(self.project.writes)
        link.sync_review_status(self.project.issue_id, False, resolved)
        self.assertEqual(len(self.project.writes), writes)
        self.assertEqual(self.project.state_id, "state-5")

    def test_labeled_merge_completes_review_state(self):
        self.project.state_id = "state-2"
        complete.complete(self.event())
        self.assertEqual(self.project.state_id, "state-3")
        self.assertEqual(self.project.writes[-1][1]["customFields"][0]["value"]["id"], "state-3")
        writes = len(self.project.writes)
        complete.complete(self.event())
        self.assertEqual(len(self.project.writes), writes)

    def test_labeled_merge_does_not_override_unrelated_or_resolved_states(self):
        for state in ("state-4", "state-5"):
            with self.subTest(state=state):
                self.project.state_id = state
                writes = len(self.project.writes)
                complete.complete(self.event())
                self.assertEqual(len(self.project.writes), writes)
                self.assertEqual(self.project.state_id, state)

    def test_unlabeled_or_unmerged_pr_cannot_complete(self):
        event = self.event()
        event["pull_request"]["labels"] = []
        complete.complete(event)
        self.assertEqual(self.project.state_id, "state-1")
        event = self.event()
        event["pull_request"]["merged"] = False
        complete.complete(event)
        self.assertFalse(self.project.writes)

    def test_transient_read_error_is_retried(self):
        calls = []

        def occasionally_unavailable(path, method="GET", data=None):
            if path.startswith(f"/api/issues/{self.project.issue_id}?") and method == "GET":
                calls.append(path)
                if len(calls) == 1:
                    raise URLError("connection temporarily unavailable")
            return self.project.api(path, method, data)

        with patch("complete.youtrack", side_effect=occasionally_unavailable), patch("complete.time.sleep") as sleep:
            complete.complete(self.event())
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(self.project.state_id, "state-3")

    def test_transient_write_failure_checks_remote_state_before_retry(self):
        writes = []

        def uncertain_write(path, method="GET", data=None):
            result = self.project.api(path, method, data)
            if path.startswith(f"/api/issues/{self.project.issue_id}?") and method == "POST":
                writes.append(path)
                if len(writes) == 1:
                    raise URLError("response lost after write")
            return result

        with patch("complete.youtrack", side_effect=uncertain_write), patch("complete.time.sleep"):
            complete.complete(self.event())
        self.assertEqual(len(writes), 1)
        self.assertEqual(self.project.state_id, "state-3")

    def test_nonretryable_write_error_fails(self):
        def denied(path, method="GET", data=None):
            if path.startswith(f"/api/issues/{self.project.issue_id}?") and method == "POST":
                raise HTTPError("https://tasks.example.test", 400, "workflow rejects transition", {}, None)
            return self.project.api(path, method, data)

        with patch("complete.youtrack", side_effect=denied), self.assertRaises(HTTPError):
            complete.complete(self.event())
        self.assertEqual(self.project.state_id, "state-1")

    def test_state_machine_issues_fail_without_overriding_transitions(self):
        original = self.project.current

        def machine_issue():
            issue = original()
            issue["customFields"][0]["$type"] = "StateMachineIssueCustomField"
            return issue

        with patch.object(self.project, "current", side_effect=machine_issue):
            with self.assertRaisesRegex(ValueError, "State-machine-controlled"):
                complete.complete(self.event())
        self.assertFalse(self.project.writes)

    def test_issue_with_missing_state_is_not_updated(self):
        self.project.state_id = "state-5"
        self.project.states[4]["isResolved"] = None
        with self.assertRaisesRegex(ValueError, "resolution metadata"):
            complete.complete(self.event())
        self.assertFalse(self.project.writes)

    def test_wrong_issue_state_field_fails_closed(self):
        self.project.field = "Different from resolved schema"
        with self.assertRaisesRegex(ValueError, "no readable state value"):
            complete.complete(self.event())


class ConfigurationTests(unittest.TestCase):
    def test_instance_path_and_label_are_consumer_defined(self):
        environment = dict(os.environ, YOUTRACK_URL="https://other.example.org/youtrack", YOUTRACK_PROJECT="OTHER", COMPLETE_ON_MERGE_LABEL="finish-on-merge")
        environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        output = subprocess.check_output(
            [sys.executable, "-c", "import common; print(common.ISSUE_URL); print(common.COMPLETE_ON_MERGE)"],
            env=environment,
            text=True,
        ).splitlines()
        self.assertEqual(output, ["https://other.example.org/youtrack/issue/", "finish-on-merge"])

    def test_service_url_is_required(self):
        environment = dict(os.environ, YOUTRACK_PROJECT="OTHER")
        environment.pop("YOUTRACK_URL", None)
        environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        result = subprocess.run([sys.executable, "-c", "import common"], env=environment, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("YOUTRACK_URL", result.stderr)


if __name__ == "__main__":
    unittest.main()
