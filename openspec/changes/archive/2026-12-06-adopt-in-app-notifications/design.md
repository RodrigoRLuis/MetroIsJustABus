# Design

## Context

See proposal.md (Why). The team decided on in-app delivery in issue #73. This change records that decision and
brings the requirement catalogue and the project context into line with it. It does not change code. These
facts constrain the wording:

- Notification never calls core (ADR-001). Passenger data could reach it only through core events or be
  entered in notification itself.
- Access tokens carry only `sub`, `role` and standard claims, with no personal data (ADR-005). Every backend
  can identify the account from a verified token alone.
- `accounts` holds `email`, `password_hash`, `role` and `display_name`, with no contact or channel columns
  (TD-010 of `add-core-schema-and-contracts`). `core.account.deleted` carries only `account_id` and is
  already routed to notification's queue.
- `contracts/openapi/notification-v1.yaml` has no subscription, preference or notification endpoints yet.

## Goals / Non-Goals

**Goals:**

- Record the decision and its rationale as ADR-007, so that each student can defend it.
- Make requirements.md describe in-app delivery, with each requirement ID and priority unchanged.
- Close the open decisions in `openspec/config.yaml` that this decision answers.

**Non-Goals:**

- Specifying or building subscriptions, preferences, delivery or history. #41, #44 and #45 do that in their
  own changes, with the specs and acceptance tests for the reworded FRs.
- The open question of how notification gets the line, stop and trip relations it needs for indirect matching
  (FR-NOT-01).
- Choosing the web polling interval (#60) or a time-based retention limit for notification history (#45).

## Decisions

### TD-001: Record the channel decision as ADR-007

Serves: FR-NOT-02, NFR-COM-04, NFR-ARC-05.

Notification channels are listed as an open, project-wide decision in the project context, and the decision
affects notification, core and web. That makes it an ADR (`docs/adr/007-in-app-notifications-only.md`,
status Proposed until the notification and core owners approve), not a change-level TD. The ADR follows the
format of ADR-004 and ADR-005: Context, Decision, Consequences, Alternatives. It covers these alternatives:

- **Email.** Rejected for the final delivery. It needs contact data in core, a way to get that data to
  notification without a call to core, an external mail provider with its own secrets, and a test double for
  the end-to-end tests.
- **Web push or SMS.** Rejected for the same reasons, plus a third-party push or SMS service and registering
  each device.
- **WebSocket or SSE push as the only path.** Rejected because invariant 8 requires the system to keep working
  without WebSockets. Polling is the baseline, and push can be added on top later without a new ADR, because
  it is still the in-app channel.

### TD-002: Reword FR-ACC-03, FR-SUB-03, FR-NOT-02 and FR-NOT-03, and keep their IDs and priorities

Serves: FR-ACC-03, FR-SUB-03, FR-NOT-02, FR-NOT-03, NFR-MNT-02, NFR-SEC-06.

The proposal contains the exact text. The project context says never to invent an ID, and the obligations
themselves stay. Only their wording assumed several channels, so each row is reworded in place.

- FR-ACC-03 drops "contact data used for notifications". Keeping it would require core to store data that
  nothing uses, against data minimisation (NFR-SEC-06).
- FR-SUB-03 drops "enabled channels". The alternative was a single in-app on/off switch. It was rejected
  because unsubscribing, or selecting no event types, already stops notifications, and a one-value channel
  list would add an endpoint field and tests with no behaviour behind them (KISS).
- FR-NOT-02 states the channel instead of deferring to preferences.
- FR-NOT-03 drops "and channel", because with one channel it adds nothing.

These rows stay as they are, and the ADR explains how they read under in-app delivery:

- FR-NOT-04: delivery means writing the notification into notification's own store. A failure there (for
  example, the database is unavailable) is still recorded and retried with backoff (2 s, 4 retries).
- FR-NOT-06: the web notification list is also the notification history.
- NFR-PRF-03: the 60 s run from the committed core change until the notification can be read through
  notification's API. The web polling interval adds to the delay the passenger notices. #60 chooses that
  interval.

### TD-003: On account deletion, notification deletes the account's subscriptions and notifications

Serves: FR-ACC-05, NFR-SEC-06, NFR-DAT-01, FR-HIS-01.

Notification consumes `core.account.deleted` (asynchronous, because core never calls notification;
`contracts/events/core.account.deleted-v1.schema.json`). It deletes the account's subscriptions,
preferences and notifications in one transaction. The consumer deduplicates on `event_id`, and deleting
again finds nothing, so a duplicate event is harmless. If notification is down, the event waits in its
durable queue (FR-NOT-05). The handler and its tests belong to the notification feature that consumes
account events (#42 or #41), not to this change.

This is a deliberate limit on FR-HIS-01 for notifications. Tickets and validations are kept against the
anonymised account because occupancy and staff reporting use them. Notifications and subscriptions are
useful only to the passenger. After deletion nobody can read them, and subscriptions show where a person
travels. The alternative, keeping them against the anonymised account id, was rejected because it keeps
personal data that has no remaining purpose (NFR-SEC-06).

### TD-004: Update the open decisions in the project context

Serves: NFR-MNT-02.

`openspec/config.yaml` lists "notification channels" and "how notification gets passenger contact data" as
open. Agents read this file before every change. If it is not updated, the next change would have to ask
again. The edit removes notification channels from the list, removes the contact-data part of the first open
decision with a reference to ADR-007, and keeps the question about line, stop and trip relations.

## Cross-component interactions

This change adds no communication path. It relies on two existing ones:

- **web → notification (REST, synchronous).** The passenger asks for their notifications and needs an answer
  right away (NFR-COM-01). Polling replaces push, so no long-lived connection is needed. The endpoint goes into
  `contracts/openapi/notification-v1.yaml` in #45. It uses the consultation budget: a 200 ms timeout and one
  retry after 50 ms. If notification is down, web shows that notifications are unavailable, and the rest of
  the app keeps working (NFR-AVL-01, invariant 7). Reads are idempotent.
- **core → broker → notification (`core.account.deleted`, asynchronous).** See TD-003 for duplicates and
  downtime. Nothing has to stay consistent across components beyond this cleanup, and the outbox together
  with a durable queue gives eventual consistency (NFR-COM-07).

## Data

No data is added or changed in this change. TD-003 fixes one lifecycle rule for notification-owned
subscriptions, preferences and notifications: they are deleted when the account is deleted. #45 decides
whether history also gets a time-based limit.

## Risks / Trade-offs

- [Passengers see notifications only while the web app is open] → This is accepted for the final delivery and
  stated in ADR-007. The demo and end-to-end tests check the in-app list. A later channel needs its own ADR.
- [The polling interval adds to the delay the passenger notices] → NFR-PRF-03 is measured until the
  notification can be read through the API, and #60 chooses an interval that leaves the passenger-visible
  delay close to 60 s.
- [Team approval of the requirements.md edit is still pending] → The requirement edit is a task in this
  change, applied on the change branch, and the PR reviewers approve it. If the team rejects any row, the
  proposal and ADR are revised before merge.
- [Issue text (#41, #44, #49) still mentions channels and contact data] → A task drafts the updated text. A
  human posts it after merge.

## Migration Plan

This change touches only documents. To roll it back, revert the squash-merge commit. That restores the
previous requirement text and open decisions, and removes ADR-007.
