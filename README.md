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
| `active-state` | Unresolved state used by draft PRs and by all PRs without a review state; required for `link` and `complete` |
| `review-state` | Optional unresolved state for ready PRs; omit for projects without a review stage |
| `completed-state` | Successfully completed **resolved** state; required for `link` and `complete` |
| `state-field` | Name of the state custom field; optional when the project has exactly one |
| `protected-states` | Optional newline-separated names of unresolved states that cannot be completed automatically |
| `status-sync-label` | Optional caller-defined GitHub label opting a PR into status synchronization; required to use status synchronization |
| `pr-number` | PR number; required for `link` |
| `review-event` | PR lifecycle action, for review readiness synchronization |
| `enable-status-sync` | For `link`, add the configured status synchronization label to the PR (default `false`) |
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
    status-sync-label: sync-work-item-status
    enable-status-sync: 'true'
    protected-states: |
      On Hold
    github-token: ${{ github.token }}
    youtrack-token: ${{ secrets.YOUTRACK_TOKEN }}
    pr-number: ${{ github.event.pull_request.number }}
    review-event: ${{ github.event.action }}
```

For the `complete` job, use the same project, URL, lifecycle states, protected states and `status-sync-label` input with `mode: complete` and `youtrack-token`. The action uses the merge event's PR metadata and does not require a GitHub token. For `activity`, only the service URL, project, and credentials are needed; no state configuration is read.

A two-state project can set `active-state: Open` and `completed-state: Done` and omit `review-state`; both draft and ready PRs then remain in `Open` until completion. Set `protected-states` for any deliberate unresolved pause, such as `HOLD`. Without that configuration, a merge opted into synchronization can complete the task from **any** unresolved state. Other resolved outcomes are always protected, regardless of their names.

Subscribe to the relevant GitHub PR and review events in the consuming repository, not inside this action. A `pull_request_target` job that edits PR metadata must exclude forked PRs and must not check out untrusted PR source. For completion, trigger only on merged PRs with the configured status synchronization label. GitHub checks, YouTrack review readiness, and work-item completion are distinct.

## Lifecycle safeguards

The action discovers the project's single-value **state-type** custom fields and the selected field's state bundle. If several state fields exist, explicitly set `state-field`. It verifies that each configured state exists, is unarchived, and has the expected `isResolved` value; updates use state IDs, not hardcoded field names or a presumed bundle. Missing or incompatible configuration fails before creating or updating a task.

- A new PR starts in `active-state` when draft or when `review-state` is not configured; otherwise ready PRs start in `review-state`.
- Draft/ready events move **only** between `active-state` and `review-state`, and only when `review-state` is configured. Other states remain untouched.
- A merged PR carrying the configured status synchronization label can complete a task from **any unresolved state** except one configured in `protected-states`. An issue already in `completed-state` is a no-op; other resolved outcomes and protected unresolved states are preserved and cause a visible job failure rather than a silent skip.
- Linking an existing issue does not require a populated or directly editable state field. If a review event encounters an empty state or a state-machine-controlled field, the backlink is still synchronized and the state transition is skipped with a log message. Completion requires a readable, directly editable state.
- YouTrack's configured workflows and transition permissions still apply. This action only writes direct state fields; **state-machine-controlled fields require separate transition-event handling** and are not automatically transitioned. Creation also requires the target project to accept the configured initial state and any other mandatory custom fields.

The status synchronization label is an explicit opt-in for draft/ready transitions and completion on merge. The consuming GitHub repository owns its label name and event filters. The shared action has no default label name and does not create repository labels. Supply the same `status-sync-label` on the `link` and `complete` jobs. Configure `youtrack-url`, `active-state`, and `completed-state`, along with any applicable `review-state` and `protected-states`, in each consuming repository.

## YouTrack title synchronization

Install `youtrack/pr-title-sync` once in YouTrack, attach it to each supported project, and configure the GitHub repository and token per project and the YouTrack URL once at the app level. Only one title-sync app should be active for a given project to avoid competing updates.

## Security

Source event workflows must use trusted code and appropriately scoped credentials. Review events are reconciled without checking out PR content. Credentials belong in GitHub Actions secrets or YouTrack app settings. The action accepts HTTP(S) service URLs for self-hosted deployments; use HTTPS for service URLs accessible beyond a trusted private network.
