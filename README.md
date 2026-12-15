# GitHub and YouTrack

Shared integration between GitHub pull requests and YouTrack tasks.

- Link a submitted PR to an existing task or create one in its configured project.
- Keep the PR title aligned with the issue summary, and the PR body linked to the canonical issue.
- Retain substantive original PR descriptions as issue comments; preserve one backlink per PR.
- Reconcile GitHub PR discussions and review threads, including edits and deletions, into YouTrack.
- Report CI failures and recoveries when the caller subscribes to `workflow_run` events.
- Follow draft/ready transitions without overriding tasks in unrelated states.
- Complete an eligible task after merging a PR carrying the configured completion label.
- Synchronize PR titles after issue-summary changes using the bundled YouTrack app.

## Configure the action

The GitHub integration is a composite action. Consuming repositories own their event subscriptions, job permissions, and secrets. Reference a full commit SHA of `joshan-kana/github-youtrack` and supply the following inputs:

| Input | Purpose |
| --- | --- |
| `mode` | `link`, `activity`, or `complete` |
| `project` | YouTrack project short name |
| `youtrack-url` | YouTrack service URL, including any self-hosted context path |
| `youtrack-token` | YouTrack API token with access to the project |
| `github-token` | GitHub token; required for `link` and `activity` |
| `active-state` | Unresolved state to use when a PR is a draft; required for `link` and `complete` |
| `review-state` | Unresolved state to use when a PR is ready; required for `link` and `complete` |
| `completed-state` | Successfully completed **resolved** state; required for `link` and `complete` |
| `state-field` | Name of the state custom field; optional when the project has exactly one |
| `completion-label` | Label permitting completion on merge; defaults to `complete-issue-on-merge` |
| `pr-number` | PR number; required for `link` |
| `review-event` | PR lifecycle action, for review readiness synchronization |
| `complete-on-merge` | For `link`, add the configured completion label to the PR (default `false`) |
| `summary` | Optional summary when creating a task |
| `description-file` | Optional report to include in the task |

For example, a project whose state field is named `Workflow` can use `Developing`, `Validating`, and `Delivered` without renaming any fields or states in YouTrack:

```yaml
- name: Link pull request
  uses: joshan-kana/github-youtrack@<full commit SHA>
  with:
    mode: link
    project: SAMPLE
    youtrack-url: https://tasks.example.org/youtrack
    state-field: Workflow
    active-state: Developing
    review-state: Validating
    completed-state: Delivered
    github-token: ${{ github.token }}
    youtrack-token: ${{ secrets.YOUTRACK_TOKEN }}
    pr-number: ${{ github.event.pull_request.number }}
    review-event: ${{ github.event.action }}
```

For the `complete` job, use the same project, URL, state and label inputs with `mode: complete` and `youtrack-token`. The action uses the merge event's PR metadata and does not require a GitHub token. For `activity`, only the service URL, project, and credentials are needed; no state configuration is read.

Subscribe to the relevant GitHub PR and review events in the consuming repository, not inside this action. A `pull_request_target` job that edits PR metadata must exclude forked PRs and must not check out untrusted PR source. For completion, trigger only on merged PRs with the configured label. GitHub checks, YouTrack review readiness, and work-item completion are distinct.

## Lifecycle safeguards

The action discovers the project's single-value **state-type** custom fields and the selected field's state bundle. If several state fields exist, explicitly set `state-field`. It verifies that each configured state exists, is unarchived, and has the expected `isResolved` value; updates use state IDs, not hardcoded field names or a presumed bundle. Missing or incompatible configuration fails before creating or updating a task.

- A new draft PR starts in `active-state`; a new ready PR starts in `review-state`.
- Draft/ready events change **only** `active-state` ↔ `review-state` on an existing task. Other states remain untouched.
- A labeled merged PR completes a task **only** when it is in `active-state` or `review-state`. A task already in `completed-state` is a no-op. Other unresolved states (including any hold/pause state) and other resolved outcomes (including dropped/rejected states) are preserved.
- YouTrack's configured workflows and transition permissions still apply. This action supports direct state-field updates; **state-machine-controlled fields require separate transition-event handling** and are not supported by the current lifecycle operations. Existing state-machine issues are rejected explicitly rather than bypassing their transitions.

The completion label must already exist in the consuming GitHub repository if `complete-on-merge: true` is used; the action does not create repository labels. Changing a project's workflow names means changing the action inputs, not the shared integration code. Consumers upgrading from an earlier action revision must explicitly supply `youtrack-url`, `active-state`, `review-state`, and `completed-state` for their existing project. No existing YouTrack records are migrated.

## YouTrack title synchronization

Install `youtrack/pr-title-sync` once in YouTrack, attach it to each supported project, and configure the GitHub repository and token per project and the YouTrack URL once at the app level. Deactivate older title-sync apps before activating the shared app to avoid competing updates.

## Security

Source event workflows must use trusted code and appropriately scoped credentials. Review events are reconciled without checking out PR content. Credentials belong in GitHub Actions secrets or YouTrack app settings. The action accepts HTTP(S) service URLs for self-hosted deployments; use HTTPS for service URLs accessible beyond a trusted private network.
