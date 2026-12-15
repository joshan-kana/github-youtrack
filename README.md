# GitHub and YouTrack

Shared integration between GitHub pull requests and YouTrack tasks.

- Link a submitted PR to an existing task or create one in its configured project.
- Keep the PR title aligned with the issue summary, and the PR body linked to the canonical issue.
- Retain substantive original PR descriptions as issue comments; preserve one backlink per PR.
- Reconcile GitHub PR discussions and review threads, including edits and deletions, into YouTrack.
- Report CI failures and recoveries when the caller subscribes to `workflow_run` events.
- Follow draft/ready transitions without overriding tasks in unrelated states.
- Complete an eligible task after merging a PR opted into status synchronization.
- Synchronize PR titles after issue-summary changes and optionally guard protected statuses using one YouTrack app.

## Configure the action

The GitHub integration is a composite action. Consuming repositories own their event subscriptions, job permissions, and secrets. Reference a full commit SHA of `joshan-kana/github-youtrack` and supply the following inputs:

| Input | Purpose |
| --- | --- |
| `mode` | `link`, `activity`, or `complete` |
| `project` | YouTrack project short name |
| `youtrack-url` | YouTrack service URL, including any self-hosted context path |
| `youtrack-token` | YouTrack API token with access to the project |
| `github-token` | GitHub token; required for `link` and `activity` |
| `active-state` | Unresolved state used for draft PRs and for ready PRs without a review stage; required only for status-aware `link` |
| `review-state` | Optional unresolved state used for ready PRs when status synchronization is enabled |
| `completed-state` | Successfully completed **resolved** state; required for `complete` |
| `state-field` | Name of the state custom field; optional if the project has exactly one (needed only for lifecycle operations) |
| `protected-states` | Optional newline-separated unresolved states protected from automatic completion |
| `status-sync-label` | Caller-defined GitHub label used to include or exclude PRs from status synchronization; required for completion, opt-out mode, or adding the label |
| `status-sync-mode` | `opt-in` (default): label enables status sync; `opt-out`: label disables it |
| `pr-number` | PR number; required for `link` |
| `review-event` | PR lifecycle action, for review readiness synchronization |
| `add-status-sync-label` | For `link`, add the configured label to the PR (default `false`); the label's effect depends on `status-sync-mode` |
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
    status-sync-label: sync-status
    add-status-sync-label: 'true'
    github-token: ${{ github.token }}
    youtrack-token: ${{ secrets.YOUTRACK_TOKEN }}
    pr-number: ${{ github.event.pull_request.number }}
    review-event: ${{ github.event.action }}
```

For `complete`, configure the same project, URL, status-sync label and mode, plus `completed-state` and any `protected-states`. The action uses the merge event's PR metadata and doesn't require a GitHub token. `activity` needs only the service URL, project and credentials; it never resolves lifecycle fields.

```yaml
- name: Complete linked task
  uses: joshan-kana/github-youtrack@<full commit SHA>
  with:
    mode: complete
    project: SAMPLE
    youtrack-url: https://tasks.example.org/youtrack
    state-field: Workflow
    completed-state: Delivered
    protected-states: |
      On Hold
    status-sync-label: sync-status
    youtrack-token: ${{ secrets.YOUTRACK_TOKEN }}
```

A repository that only needs PR backlinks can omit **all lifecycle inputs** and the synchronization label. Existing issues can be linked without a state field; newly created issues use the project's default field values. YouTrack can reject creation if a mandatory field has no default.

To synchronize statuses by default, use `status-sync-mode: opt-out` and `status-sync-label: no-sync-status` in **both** `link` and `complete`. PRs without that label get draft/ready status updates and completion on merge. Add `no-sync-status` to any PR that must not change its YouTrack status. For opt-in, use the default mode and label name such as `sync-status`, and add it to PRs that should synchronize. Subscribe the link job to `pull_request_target` actions `labeled` and `unlabeled` so adding or removing the configured label immediately reconciles draft/ready status. Do not filter out `unlabeled` events in the consuming job. For opt-out, the completion job must handle merges *without* the exclusion label. The label only controls status operations, not backlinks, title updates or activity mirroring.

A two-state project can set `active-state: Open` for status-aware `link`, `completed-state: Done` for `complete`, and omit `review-state`. Draft and ready PRs both use `Open` when opting into synchronization. Set `protected-states` for a deliberate unresolved pause, such as `HOLD`. Otherwise a merge opted into synchronization can complete the task from **any** unresolved state. Other resolved outcomes are always protected, regardless of their names.

Subscribe to the relevant GitHub PR and review events in the consuming repository, not inside this action. A `pull_request_target` job that edits PR metadata must exclude forked PRs and must not check out untrusted PR source. For completion, handle labeled merges in opt-in mode or unlabeled merges in opt-out mode. GitHub checks, YouTrack review readiness, and work-item completion are distinct.

## Lifecycle safeguards

When status synchronization is enabled, the action discovers the project's single-value **state-type** custom fields and the selected field's state bundle. If several state fields exist, explicitly set `state-field`. It checks only the states needed by the operation: Active/Review for linking and Completed/protected states for completion. It verifies that they exist, are unarchived, and have appropriate `isResolved` values; writes use state IDs. Backlink-only linking needs none of these settings.

- When status synchronization is disabled for a PR, new tasks use YouTrack project defaults. When enabled, a newly created task starts in `active-state` for a draft PR; for a ready PR it starts in `review-state` if configured, otherwise `active-state`.
- Draft/ready events move **only** between `active-state` and `review-state`, and only when `review-state` is configured. Other states remain untouched.
- A merged PR selected by the configured label mode can complete a task from **any unresolved state** except one configured in `protected-states`. An issue already in `completed-state` is a no-op; other resolved outcomes and protected unresolved states are preserved and cause a visible job failure rather than a silent skip.
- Linking an existing issue does not require a populated or directly editable state field. If a review event encounters an empty state or a state-machine-controlled field, the backlink is still synchronized and the state transition is skipped with a log message. Completion requires a readable, directly editable state.
- YouTrack's configured workflows and transition permissions still apply. This action only writes direct state fields; **state-machine-controlled fields require separate transition-event handling** and are not automatically transitioned. Creation also requires the target project to accept the configured initial state and any other mandatory custom fields.

The consumer chooses whether the label opts PRs into or out of initial status selection, draft/ready transitions and completion on merge. The shared action has no default label name and doesn't create repository labels. Use the same `status-sync-label` and `status-sync-mode` for `link` and `complete`. `add-status-sync-label` only adds the label; in opt-out mode, doing so **disables** synchronization for that PR.

## YouTrack app

Install or update **one** app from `youtrack/pr-title-sync` and attach it to the supported projects. It contains two independent workflow rules: GitHub PR title synchronization and optional protection of project statuses.

Configure the GitHub repository and token per project and the HTTP(S) YouTrack service URL (including any self-hosted context path) globally for title synchronization. The status guard is **off by default**. To enable it, set the following additional project settings:

- **GitHub integration user:** The YouTrack account behind the GitHub Actions API token. Use a dedicated account so manual changes use a different identity.
- **Status field:** The project's state field, matching `state-field` in the action.
- **Protected states:** Comma-separated state names (for example, `HOLD`). Leave this empty to disable the guard entirely. Keep the names aligned with the action's newline-separated `protected-states`.

The guard rejects attempts by the integration user to move an issue out of a protected state in the YouTrack update transaction. This prevents a concurrent move to `HOLD` from being overwritten by a delayed automation request, even after its earlier client-side status check. It does not block other users from deliberately changing the status, subject to their permissions and other workflows.

The guard becomes effective only after the updated app is installed, attached and configured with the integration account, status field and protected states. Without it, the action's `protected-states` check is an early safeguard rather than an atomic guarantee.

## Security

Source event workflows must use trusted code and appropriately scoped credentials. Review events are reconciled without checking out PR content. Credentials belong in GitHub Actions secrets or YouTrack app settings. The action accepts HTTP(S) service URLs for self-hosted deployments; use HTTPS for service URLs accessible beyond a trusted private network.
