# Review: adopt-in-app-notifications

Branch: `spec/adopt-in-app-notifications`. This change touches documents only, so the evidence is document
checks and `openspec validate`. Every command below was run while applying the change on 2026-12-01.

## Human decisions recorded during apply

- The earlier change `decide-notification-channels` also wrote an ADR for this decision (then numbered 005),
  but with a different deletion rule: it kept notification history after account deletion, edited three rows
  and gated each row on team approval. The user chose this change instead: notifications are deleted with the
  account (TD-003, as in issue #73), FR-NOT-03 is reworded too, and the PR review is the approval gate.
  `decide-notification-channels` was removed and never reached `main`.
- On 2026-12-04 the user renumbered the ADR from 005 to 006. The file, its title and every reference in this
  change and in `openspec/config.yaml` then said ADR-006. All checks below were run again against the new path
  and passed with the same results.
- On 2026-12-06 the branch was rebuilt on `origin/main` (`d0dab17`), because the earlier branch was based on
  the commits of `add-core-schema-and-contracts` from before their squash-merge (#72). Main had renumbered
  the ADRs, so the references were updated: migrations is ADR-004 and token signing is ADR-005. All checks were
  run again on the rebuilt branch (see "Recheck after rebase").
- On 2026-12-06 #78 was merged to `main` with ADR-006 "Production Deployment to a VM with a Self-Hosted
  Runner", so this change's ADR was renumbered from 006 to 007: the file is now
  `docs/adr/007-in-app-notifications-only.md`, and its title and every reference in this change and in
  `openspec/config.yaml` say ADR-007. ADR-008 is taken by `add-accounts-and-authentication` (deployment
  secrets), which merges after this change. See "Recheck after renumbering to ADR-007".
- On 2026-12-06, after the notification and core owners approved it on PR #80, ADR-007 was set to
  `Status: Accepted` (see "ADR-007 approval and requirement edit approval").

## Claims

### 1.1 ADR-007 written

- Claim: `docs/adr/007-in-app-notifications-only.md` exists in the ADR-004/005 format (Status Proposed, Date,
  Context, Decision, Consequences, Alternatives). It covers the in-app store per account, addressing by `sub`,
  web polling with optional push, NFR-PRF-03 measured until the notification is readable through the API,
  FR-NOT-04 and FR-NOT-06 under in-app delivery, cleanup on `core.account.deleted` with the FR-HIS-01 limit,
  the rejected alternatives, and the new-channel rule.
- Command: `test -f docs/adr/007-in-app-notifications-only.md; grep -c "^## " docs/adr/007-in-app-notifications-only.md`
- Exit code: 0 and 0 (prints `4`)
- Verdict: PASS

### 2.1 Requirement rows reworded

- Claim: FR-ACC-03, FR-SUB-03, FR-NOT-02 and FR-NOT-03 carry the proposed text from proposal.md. IDs and
  priorities (all Must) are unchanged, and no other row changed.
- Command: `git diff --stat requirements.md; git diff -U0 requirements.md | grep '^[-+]|'`
- Exit code: 0 (`1 file changed, 4 insertions(+), 4 deletions(-)`, and the eight changed lines are those four rows)
- Verdict: PASS. The team's approval of the wording is given through PR review (see 4.1).

### 2.2 Project context updated

- Claim: in `openspec/config.yaml`, "notification channels" is no longer an open decision, and the first open
  decision covers only the line, stop and trip relations for indirect matching (FR-NOT-01), with all three
  options kept and a note that contact data is not needed (ADR-007).
- Command: `python3 -c "import yaml;yaml.safe_load(open('openspec/config.yaml'))"; openspec validate --all --strict`
- Exit code: 0 and 0 (4 passed, 0 failed)
- Verdict: PASS

### 2.3 Drift check

- Claim: outside ADR-007, the requirement catalogue, specs, project context, contracts, ADRs and README no
  longer mention notification channels or contact data, except the config line that says contact data is not
  needed (it describes the in-app decision).
- Command: `grep -rniE "contact data|channel" requirements.md openspec/specs openspec/config.yaml contracts docs/adr README.md`
- Exit code: 0. Hits: `docs/adr/007-in-app-notifications-only.md` (13 lines) and `openspec/config.yaml:63`.
  No other hits.
- Extra check: the same grep over the whole repository (excluding `.git`, `node_modules`, archived changes, this
  change and the PDF brief) also finds AMQP channel code in `core/messaging.py` and
  `tests/test_event_routing.py`. That is the RabbitMQ channel, not a notification channel, so it is not drift.
- Verdict: PASS. No drift found. The GitHub issues still use the old wording; see "Issue updates".

## Issue updates

Drafts only. The issues were not edited. A human posts each draft after this change merges, then closes #73.
Each draft replaces the issue's Goal, Scope, Acceptance Criteria and Requirements sections. Wording that
changed from the current issue text is listed under "Changes".

### Draft for #41: Notification Service: Subscriptions and notification preferences

Changes: the goal no longer says "and how"; "enabled channels" is removed from scope and criteria; ADR-007 is
referenced.

```markdown
Goal

Let passengers choose which lines, stops and trips they want to be notified about, and which types of events
interest them. Notifications are in-app only (ADR-007), so there are no channel preferences.

Scope

- Implement endpoints to create, list, modify and remove subscriptions to a line, a stop or a trip.
- Implement endpoints to read and update notification preferences: the types of events of interest.
- Verify the JWT and the passenger role inside the Notification Service, before any business logic.
- Validate all input and publish the endpoints in `contracts/openapi/notification-v1.yaml`, with no channel
  fields.

Acceptance Criteria

- [ ] Passengers can subscribe to a line, a stop or a scheduled trip.
- [ ] Passengers can list, modify and remove their subscriptions.
- [ ] Passengers can set the types of events they are interested in.
- [ ] A passenger can never read or change another passenger's subscriptions or preferences.
- [ ] Requests without a valid token or with the wrong role are rejected.
- [ ] Automated tests cover subscription and preference management.

Requirements

FR-SUB-01, FR-SUB-02, FR-SUB-03 — Subscriptions and notification preferences (types of events of interest).
NFR-SEC-01 — Authentication and role-based authorization.
```

### Draft for #44: Notification Service: Deliver notifications with deduplication, retries and backoff

Changes: delivery is writing the notification into the in-app store; "per change and channel" becomes "per
change"; the task "decide the supported notification channels" is removed because ADR-007 made that decision;
the 60 s target is measured until the notification can be read through the API.

```markdown
Goal

Deliver each notification exactly once into the passenger's in-app notification store, and retry failed
deliveries.

Scope

- Deliver notifications in-app (ADR-007): store each notification for the passenger's account in the
  Notification Service's database, addressed by account id. No email, push or SMS.
- Guarantee at most one notification per passenger and change.
- Record the delivery status of each notification and retry failed deliveries (for example, a failed write to
  the store) with backoff up to a limit (2 s per attempt, 4 retries after 1, 2, 4 and 8 s).

Acceptance Criteria

- [ ] A passenger receives at most one notification per change, even when events or deliveries are retried.
- [ ] The delivery status of each notification is recorded.
- [ ] Failed deliveries are retried with backoff and marked as failed after the limit.
- [ ] Notifications can be read through the Notification Service's API within 60 s of the change under
      nominal conditions.
- [ ] Automated tests cover duplicate delivery, retries, retry exhaustion and worker restart.

Requirements

FR-NOT-02 — In-app delivery.
FR-NOT-03 — At most one notification per change.
FR-NOT-04 — Delivery status recorded; retries with backoff.
NFR-REL-01 — No duplicate notifications on communication failures.
NFR-PRF-03 — Notifications delivered within 60 s.
```

### Draft for #49: Core Backend: Accounts and Authentication

Changes: profile management no longer includes contact data; core stores no contact data for notifications
(ADR-007).

```markdown
## Goal
Implement passenger and staff accounts and the authentication used by every backend.

## Scope
- Implement account creation for passengers.
- Implement login that issues a JWT with the account id and the role (`passenger` or `staff`).
- Implement profile management. Notifications are in-app only and addressed by account id (ADR-007), so the
  profile holds no contact data for notifications.
- Implement account and personal data deletion.
- Store passwords with a strong adaptive hash and minimise personal data.

## Acceptance Criteria
- [ ] Passengers can create an account and authenticate.
- [ ] Staff functionality is restricted to users with the staff role.
- [ ] Passengers can manage their profile.
- [ ] Passwords are stored with a strong adaptive hash and never logged.
- [ ] The token format is documented so that Ticketing and Notification can verify it.
- [ ] Automated tests cover registration, login, role checks and profile management.

## Requirements
FR-ACC — Accounts and access (FR-ACC-01 to FR-ACC-05).
NFR-SEC-01 — Authentication and role-based authorization.
NFR-SEC-06 — Password hashing and GDPR-compliant personal data.
```

### Claim 3.1

- Claim: review.md has one draft each for #41, #44 and #49. No issue was edited.
- Command: `grep -cE "^### Draft for #(41|44|49):" openspec/changes/adopt-in-app-notifications/review.md`
- Exit code: 0 (prints `3`)
- Verdict: PASS
- Note: TD-003 assigns the `core.account.deleted` cleanup handler to #42 or #41. It is not in any of these
  drafts, because task 3.1 does not cover it. Whoever plans #41 or #42 must include it.

## Validation and deferred claims

### 4.1 Change validates

- Claim: the change passes strict validation.
- Command: `openspec validate adopt-in-app-notifications --strict`
- Exit code: 0 (`Change 'adopt-in-app-notifications' is valid`; INFO: `skip_specs` is set, zero deltas accepted)
- Verdict: PASS

### Acceptance tests for the reworded requirements

- Claim: FR-ACC-03, FR-SUB-03, FR-NOT-02 and FR-NOT-03 have acceptance tests carrying their IDs.
- Command: none. This change rewords the requirements and implements no behaviour.
- Verdict: DEFERRED
- Rationale and follow-up: the behaviour is built and tested by the feature changes. FR-ACC-03 in #49 (profile
  without contact data), FR-SUB-03 in #41 (preferences are types of events of interest), FR-NOT-02 in #44
  (store per account) and #45 (API that web polls), and FR-NOT-03 in #44 (at most one notification per
  change). Each feature's tests name the requirement ID (for example `test_fr_not_03_...`).

### ADR-007 approval and requirement edit approval

- Claim: the notification and core owners approve ADR-007, and the team approves the four requirement rows.
- Command: none. Approval is a human action.
- Verdict: PASS
- Evidence: on PR #80, JSimoes04 (notification owner) approved on 2026-12-06 at `d631ee5`, and Daniel Ferreira
  (core owner, PR author) confirmed the core owner's approval on 2026-12-06. ADR-007 is now
  `Status: Accepted`. No requirement row was rejected.
- Follow-up: the push of the renumbering (`b78eba7`) dismissed the approval at `d631ee5`. The merge still needs
  one approval of the final head by a reviewer who is not the author (human gate in `openspec/config.yaml`).

### Recheck after rebase

- Claim: on the branch rebuilt on `origin/main` (`d0dab17`), every earlier claim still holds: ADR-007 exists
  with its 4 sections, `requirements.md` differs from `main` in exactly the four rows, the drift check finds
  hits only in ADR-007 and the ADR-007 line of the config, the config is valid YAML, and the change validates.
- Command: `test -f docs/adr/007-in-app-notifications-only.md; grep -c "^## " docs/adr/007-in-app-notifications-only.md; git diff --stat origin/main -- requirements.md; grep -rniE "contact data|channel" requirements.md openspec/specs openspec/config.yaml contracts docs/adr README.md; python3 -c "import yaml;yaml.safe_load(open('openspec/config.yaml'))"; openspec validate --all --strict; openspec validate adopt-in-app-notifications --strict`
- Exit code: 0 for each (`4`; `4 insertions(+), 4 deletions(-)`; 13 + 1 hits; 4 passed, 0 failed; valid)
- Verdict: PASS

### Recheck after renumbering to ADR-007

- Claim: with `main` at `fb319dc` (#78, which adds ADR-006 "Production Deployment") merged in, `docs/adr/` holds
  exactly one file per number (001 to 007), this change's ADR is `docs/adr/007-in-app-notifications-only.md`
  with its 4 sections, no reference to the old number remains outside the history notes above and #78's own
  ADR-006, and every earlier check still passes.
- Command: `ls docs/adr; test -f docs/adr/007-in-app-notifications-only.md; grep -c "^## " docs/adr/007-in-app-notifications-only.md; git diff --stat origin/main -- requirements.md; grep -rniE "contact data|channel" requirements.md openspec/specs openspec/config.yaml contracts docs/adr README.md; grep -rn "ADR-006" --include=*.md --include=*.yaml . | grep -v openspec/changes/archive; python3 -c "import yaml;yaml.safe_load(open('openspec/config.yaml'))"; openspec validate --all --strict; openspec validate adopt-in-app-notifications --strict`
- Exit code: 0 for each (seven ADR files; `4`; `4 insertions(+), 4 deletions(-)`; 13 + 1 hits; `ADR-006` only in
  ADR-002's "Extended by" line, ADR-006 itself, the two history notes and this entry; 4 passed, 0 failed; valid)
- Verdict: PASS
