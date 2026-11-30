# Design

## Context

See proposal.md - Why. Current state that shapes the decision:

- Notification consumes core events and never calls core (ADR-001). It verifies access tokens locally; the
  token's `sub` is the account UUID and carries no email or name (ADR-004, Proposed on
  `feat/add-core-schema-and-contracts`).
- Core's `accounts` table has `email` (login) and `display_name` but no contact columns, pending this decision
  (TD-010 in `add-core-schema-and-contracts`). Core events carry no personal data; `core.account.deleted` carries
  only `{account_id}` and is already bound to `notification.core-events.v1` (TD-013 there).
- Notification today has only `processed_events` (event dedupe). Subscriptions, preferences and notifications are
  built by FEAT-NOT-02 to -06.
- The course brief asks that affected passengers are notified and can control subscriptions and preferences; it
  names no channel. Native mobile apps are deferred in the project context.
- Requirement rows that assume several channels or contact data: FR-ACC-03, FR-SUB-03, FR-NOT-02. FR-HIS-01
  asks to retain notification history, which issue #73's deletion of notifications would contradict; TD-005
  keeps the history instead.

## Goals / Non-Goals

**Goals:**

- One recorded, defensible answer to "which channels, and where does contact data come from", in ADR-005.
- Requirement wording that a feature spec can implement and test without a channel or contact data.
- Clear inputs for FEAT-NOT-02 to -06 and FEAT-WEB-05: addressing, read path, latency measurement point,
  deletion.

**Non-Goals:**

- The other half of the first open decision: how notification gets the line, stop and trip relations for
  indirect matching (FR-NOT-01). It stays open and goes to its own ADR.
- Notification's API, tables, retention period and polling interval. Those are specified by the features.
- Any code, contract, event, migration or deployment change.

## Decisions

### TD-001: In-app is the only notification channel (ADR-005)

Serves: FR-NOT-02, FR-SUB-03, NFR-SEC-06, NFR-ARC-05.

For the final delivery, a notification is a record stored per account in notification's database and shown in
web. There is no email, push or SMS. Adding a channel later needs a new ADR, because it brings contact data, an
external provider and new failure modes. The decision is project-wide, so it is ADR-005, written by the
notification owner and approved by the core owner.

- Rejected: email. It needs an address in notification (see TD-002), an SMTP provider per environment as a
  secret, bounce and retry handling, and a mail catcher in tests. That is a lot of work for a channel the brief
  does not ask for, in the time left before 2026-12-11.
- Rejected: web push. It needs a service worker, VAPID keys, browser permission prompts and a push service that
  the tests cannot run against.
- Rejected: SMS. Paid provider and phone numbers, the most sensitive contact data of the three.
- Rejected: in-app now plus a stubbed email channel. A channel that never delivers is untestable and would still
  pull contact data into the model.

### TD-002: Notification addresses passengers by account id and holds no contact data

Serves: NFR-SEC-06, FR-ACC-03, NFR-ARC-04.

Every subscription, preference and notification is keyed by `account_id`, taken from the verified token's `sub`
(invariant 1). Notification stores no email, phone number or name. Core events stay free of personal data and
`accounts` gets no contact columns, so TD-010 stays as it is.

This resolves the contact-data part of the first open decision in the project context. Its three options were:

- Rejected: contact data carried in core events. Personal data would sit in the broker, in dead-letter queues
  and in logs, and every consumer would receive it.
- Rejected: a local copy of contact data fed by core events. Same exposure, plus a copy that must be erased on
  account deletion.
- Rejected: contact data entered directly in notification. Needed only for an external channel, which TD-001
  excludes.

### TD-003: Web reads notifications by polling; push is optional

Serves: FR-NOT-06, NFR-AVL-01, NFR-AVL-03.

Web shows notifications by polling notification's REST API. That keeps notifications working when WebSockets or
event delivery are down (invariant 8) and uses only the existing web -> notification path. WebSocket or SSE push
may be added on top by FEAT-WEB-05, never as the only path.

- Rejected: WebSocket as the delivery path. It would still need polling as a fallback, so it adds a second path
  without removing the first.

### TD-004: What "delivered" means for an in-app notification

Serves: NFR-PRF-03, FR-NOT-03, FR-NOT-04.

- A notification is delivered when it is committed in notification's database and readable through
  notification's API. NFR-PRF-03 (60 s) is measured from the core event's `occurred_at` to that moment. The
  polling interval is added on top of it in the browser; FEAT-WEB-05 sets it and documents it.
- FR-NOT-03 stays as written: with one channel, "per relevant change and channel" means one notification per
  account and relevant change, enforced by a database unique constraint (invariant 4).
- FR-NOT-04 stays as written: the delivery status is recorded per notification, and a failed delivery is a
  failed store step, retried with backoff through the consumer's redelivery policy up to a limit and then
  dead-lettered (FEAT-BRK-01, FEAT-BRK-03).

- Rejected: measuring NFR-PRF-03 to the moment the passenger sees the notification. It depends on whether the
  passenger has the app open, which the system cannot control or test.

### TD-005: Account deletion stops notifications and keeps history

Serves: FR-ACC-05, FR-HIS-01, NFR-SEC-06, NFR-DAT-01.

On `core.account.deleted`, notification deletes the account's subscriptions and preferences in one transaction
(invariant 3), so no further notification is produced for that account. Notifications already delivered stay as
history under the account id (FR-HIS-01), like tickets and validations in ticketing. Core clears the account's
personal fields and keeps only its id (TD-010), so no component can link the kept rows to a name or email. How
long notification history is kept is notification's retention policy (NFR-DAT-01), set by FEAT-NOT-06. The
handler is idempotent: a redelivered event finds nothing left to delete and is also caught by
`processed_events`.

This deviates from issue #73, which also deletes the account's notifications; the issue is corrected in task 3.2.

Interaction: core -> broker -> notification, asynchronous because core must not wait for notification
(NFR-COM-04); contract `contracts/events/core.account.deleted-v1.schema.json`; publisher retries from core's
outbox; while notification is down the event waits in its queue and is applied after recovery (NFR-COM-05,
FR-NOT-05); duplicates are deduplicated on `event_id` (NFR-COM-06); consistency is eventual, through the outbox
(NFR-COM-07).

- Rejected: deleting the notifications too, as issue #73 proposed. It contradicts FR-HIS-01, a Must, unless that
  requirement is edited, and it gains nothing once the core account row holds no personal data.
- Rejected: anonymising notifications (dropping `account_id`, keeping the text). An unlinked notification has no
  reader, and the id is already pseudonymous after TD-010.
- Rejected: keeping subscriptions until a retention period ends. They would keep producing notifications for an
  account nobody can use, and they show which lines and stops a person uses.

### TD-006: Proposed requirement edits

Serves: NFR-MNT-02, NFR-MNT-01.

IDs and priorities stay; no requirement is added or removed. The edit is applied to `requirements.md` only after
team approval.

| ID | Current text | Proposed text |
|---|---|---|
| FR-ACC-03 | Passengers shall be able to manage their profile and the contact data used for notifications. | Passengers shall be able to manage their profile. |
| FR-SUB-03 | Passengers shall be able to set notification preferences: enabled channels and types of events of interest. | Passengers shall be able to set notification preferences: the types of events of interest. |
| FR-NOT-02 | Notifications shall be delivered through the channels chosen in the passenger's preferences. | Notifications shall be delivered in-app: stored for the passenger's account and shown in the web app. |

Unchanged on purpose: FR-NOT-03 and FR-NOT-04 (TD-004), FR-NOT-06 (already in-app), FR-HIS-01 (TD-005 keeps
the history), FR-ACC-05, NFR-PRF-03.

- Rejected for FR-SUB-03: keeping "enabled channels" with the single value `in_app`. A preference with one
  possible value cannot be tested meaningfully. A global on/off switch is the fallback if the team wants one;
  it would read "whether notifications are enabled and the types of events of interest".
- Rejected: editing only the ADR and leaving requirements.md. The project context makes requirements.md the
  source of truth, so the two would disagree (NFR-MNT-02).

## Risks / Trade-offs

- [Passengers only learn about a disruption when they open the web app] → Accepted for the final delivery and
  stated in the ADR; disruptions are also highlighted in consultation screens (NFR-USA-02).
- [An access token stays valid for up to 30 minutes after account deletion (ADR-004), so a deleted passenger
  could create a subscription after TD-005 ran] → Team decision: every backend rejects requests from deleted
  accounts (core checks `deleted_at`; ticketing and notification keep a list of deleted account ids fed by
  `core.account.deleted` and answer 401 `ACCOUNT_DELETED`), which ends all of the account's sessions. It changes
  ADR-004 and is planned in a separate change, not in this one.
- [Kept notification history is still personal data under the GDPR, because it is linked to an account id] →
  The id cannot be linked to a person after TD-010 anonymises the account row, and FEAT-NOT-06 bounds how long
  the history is kept (NFR-DAT-01).
- [Team does not approve one of the requirement edits] → Each row is independent; ADR-005 stays Proposed and the
  open decision in the project context stays until the edit is agreed or the ADR is changed.
- [Config timeouts for "notification delivery" (2 s, 4 retries) describe an external call that no longer exists]
  → They stay valid for a future channel; for in-app delivery the consumer retry policy applies (TD-004). No
  config change proposed.
- [ADR-004, which TD-002 builds on, is still Proposed and only on `feat/add-core-schema-and-contracts`] →
  ADR-005 references it by number; if ADR-004 changes the claim name, ADR-005 is updated in the same PR.

## Migration Plan

Documentation only. Order: ADR-005 (Proposed) → team review of TD-006 → `requirements.md` edit → project context
open decisions in `openspec/config.yaml` → issue wording proposals. Rollback: revert the commits. Once ADR-005 is
Accepted, changing the decision means a new ADR that supersedes it.
