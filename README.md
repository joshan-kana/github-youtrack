# GitHub and YouTrack

Shared integration between GitHub pull requests and YouTrack tasks.

- Link a submitted PR to an existing task or create one in its configured project.
- Keep the PR title aligned with the issue summary, and the PR body linked to the canonical issue.
- Retain substantive original PR descriptions as issue comments; preserve one backlink per PR.
- Reconcile GitHub PR discussions and review threads, including edits and deletions, into YouTrack.
- Report CI failures and recoveries when the caller subscribes to `workflow_run` events.
- Follow draft/ready review transitions without overriding tasks in unrelated states.
- Close a task after merging a PR carrying `complete-issue-on-merge`.
- Synchronize PR titles after issue-summary changes using the bundled YouTrack app.

The GitHub integration is a composite action. Consuming repositories own the events and the job permissions. Call `joshan-kana/github-youtrack@<full commit SHA>` with `mode`, `project` and `youtrack-token`. The `link` and `activity` modes also require `github-token`. The action reads the invoking repository from GitHub's context; no checkout or build step is required. Use `mode: link` and `pr-number` for a separate job, such as one publishing an update report, with optional `summary`, `description-file`, and `complete-on-merge` inputs.

Install `youtrack/pr-title-sync` once in YouTrack, attach it to each supported project, and configure the GitHub repository and token per project and the YouTrack URL once at the app level. Deactivate older title-sync apps before activating the shared app to avoid competing updates.

Source event workflows must use trusted code and appropriately scoped credentials. `pull_request_target` jobs that modify PR metadata must exclude forked submissions; never check out untrusted PR source in a privileged job. Review events are reconciled without checking out PR content. Credentials belong in GitHub Actions secrets or YouTrack app settings.
