# GitHub and YouTrack

Shared integration between GitHub pull requests and YouTrack tasks.

- Link a submitted PR to an existing task or create one in its configured project.
- Keep the PR title aligned with the issue summary, and the PR body linked to the canonical issue.
- Retain substantive original PR descriptions as issue comments; preserve one backlink per PR.
- Reconcile GitHub PR discussions and review threads, including edits and deletions, into YouTrack.
- Report CI failures and recoveries when the caller subscribes to `workflow_run` events.
- Follow draft/ready transitions without overriding tasks in unrelated states.
- Complete an eligible task after merging a PR opted into status synchronization.
- Synchronize PR titles after issue-summary changes using the bundled YouTrack app.
- Prevent the integration from overriding protected statuses with a transaction-level YouTrack workflow.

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
| `status-sync-label` | Caller-defined GitHub label opting a PR into draft/ready synchronization and completion on merge; required for `complete` |
| `pr-number` | PR number; required for `link` |
| `review-event` | PR lifecycle action, for review readiness synchronization |
| `enable-status-sync` | For `link`, opt into status synchronization and add its label to the PR (default `false`) |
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
    enable-status-sync: 'true'
    github-token: ${{ github.token }}
    youtrack-token: ${{ secrets.YOUTRACK_TOKEN }}
    pr-number: ${{ github.event.pull_request.number }}
    review-event: ${{ github.event.action }}
```

For `complete`, configure the same project, URL and label, plus `completed-state` and any `protected-states`. The action uses the merge event's PR metadata and doesn't require a GitHub token. `activity` needs only the service URL, project and credentials; it never resolves lifecycle fields.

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

A two-state project can set `active-state: Open` for status-aware `link`, `completed-state: Done` for `complete`, and omit `review-state`. Draft and ready PRs both use `Open` when opting into synchronization. Set `protected-states` for a deliberate unresolved pause, such as `HOLD`. Otherwise a merge opted into synchronization can complete the task from **any** unresolved state. Other resolved outcomes are always protected, regardless of their names.

Subscribe to the relevant GitHub PR and review events in the consuming repository, not inside this action. A `pull_request_target` job that edits PR metadata must exclude forked PRs and must not check out untrusted PR source. For completion, trigger only on merged PRs with the configured status synchronization label. GitHub checks, YouTrack review readiness, and work-item completion are distinct.

## Lifecycle safeguards

When status synchronization is enabled, the action discovers the project's single-value **state-type** custom fields and the selected field's state bundle. If several state fields exist, explicitly set `state-field`. It checks only the states needed by the operation: Active/Review for linking and Completed/protected states for completion. It verifies that they exist, are unarchived, and have appropriate `isResolved` values; writes use state IDs. Backlink-only linking needs none of these settings.

- Without the configured status-sync label (or `enable-status-sync: true`), new tasks use YouTrack project defaults. With synchronization enabled, a newly created task starts in `active-state` for a draft PR; for a ready PR it starts in `review-state` if configured, otherwise `active-state`.
- Draft/ready events move **only** between `active-state` and `review-state`, and only when `review-state` is configured. Other states remain untouched.
- A merged PR carrying the configured status synchronization label can complete a task from **any unresolved state** except one configured in `protected-states`. An issue already in `completed-state` is a no-op; other resolved outcomes and protected unresolved states are preserved and cause a visible job failure rather than a silent skip.
- Linking an existing issue does not require a populated or directly editable state field. If a review event encounters an empty state or a state-machine-controlled field, the backlink is still synchronized and the state transition is skipped with a log message. Completion requires a readable, directly editable state.
- YouTrack's configured workflows and transition permissions still apply. This action only writes direct state fields; **state-machine-controlled fields require separate transition-event handling** and are not automatically transitioned. Creation also requires the target project to accept the configured initial state and any other mandatory custom fields.

The status synchronization label is an explicit opt-in for initial status selection, draft/ready transitions and completion on merge. The consuming GitHub repository owns the label name and event filters. The shared action has no default label name and doesn't create repository labels. Use the same `status-sync-label` on `link` and `complete` jobs when synchronization is desired.

## Atomic protection for paused work

The action checks `protected-states` before submitting a completion update. That check alone cannot prevent a concurrent manual status change between the read and the write. For atomic protection, install the separate YouTrack app in `youtrack/status-guard` and attach it to each project where `sync-status` may change an issue's status.

Configure the app's project settings:

- **GitHub integration user:** Select the YouTrack account that owns the GitHub Actions API token. Use a dedicated account, not the same account used for manual issue changes.
- **State field:** The exact project field updated by the action (`state-field`).
- **Protected states:** Comma-separated exact state names, matching the values supplied to the action's newline-separated `protected-states` input. For example, `HOLD` or `On Hold, Awaiting Approval`.

The app rejects any attempt by that integration account to move an issue *out of* a protected state. Its rule checks the previous state within the same YouTrack transaction as the attempted update, so a manual move to `HOLD` cannot be overwritten by an in-flight status sync. A rejected request fails the GitHub Action rather than reporting successful completion. Other users can still change the state manually, subject to their project permissions and other workflows.

**The atomic safeguard is active only after the app has been installed, attached to the project, and configured for the actual integration account and state field.** The repository alone does not install or activate it. Keep the action's `protected-states` as an early check, but don't mistake that client-side check for the atomic guarantee.

## YouTrack title synchronization

Install `youtrack/pr-title-sync` once in YouTrack, attach it to each supported project, and configure the GitHub repository and token per project and the YouTrack service URL once at the app level. HTTP(S) service URLs with self-hosted context paths are supported, consistently with the action. Only one title-sync app should be active for a given project to avoid competing updates.

## Security

Source event workflows must use trusted code and appropriately scoped credentials. Review events are reconciled without checking out PR content. Credentials belong in GitHub Actions secrets or YouTrack app settings. The action accepts HTTP(S) service URLs for self-hosted deployments; use HTTPS for service URLs accessible beyond a trusted private network.
