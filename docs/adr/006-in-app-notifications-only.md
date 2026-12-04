# ADR-006: In-App Notifications Only

- Status: Proposed
- Date: 2026-12-01

## Context

The notification channels were an open decision in the project context. Several requirements assumed more
than one channel and passenger contact data (FR-ACC-03, FR-SUB-03, FR-NOT-02, FR-NOT-03). Any channel outside
the web app needs contact data. Notification must never call core (ADR-001), so that data would have to travel
in core events or be entered in notification itself. Access tokens carry only `sub`, `role` and standard
claims, with no personal data (ADR-005), and `accounts` has no contact columns (TD-010 of
`add-core-schema-and-contracts`). The project invariants require the system to keep working without
WebSockets (invariant 8). The team decided on the channel in issue #73.

## Decision

- For the final delivery, notifications are delivered in-app only. There is no email, push or SMS.
- Notification stores each notification for its account in its own database. Notifications are addressed by
  account id, the `sub` claim of the access token (ADR-005). Notification holds no passenger contact data, and
  core events carry none.
- Web shows notifications by polling notification's REST API. WebSocket or SSE push may be added on top later
  without a new ADR, because it is still the in-app channel. Polling stays the baseline.
- Delivery means writing the notification into notification's store. NFR-PRF-03 (60 s) is measured from the
  committed core change until the notification can be read through notification's API. The web polling
  interval adds to the delay the passenger notices and is chosen with the web notification screen (#60).
- FR-NOT-04 applies to the store step: its delivery status is recorded, and a failed write (for example, the
  database is unavailable) is retried with backoff (2 s per attempt, 4 retries after 1, 2, 4 and 8 s) up to
  the limit.
- FR-NOT-06: the web notification list is also the notification history.
- On `core.account.deleted`, notification deletes the account's subscriptions, preferences and notifications
  in one transaction. The consumer deduplicates on `event_id`, and a repeated deletion finds nothing, so a
  duplicate event is harmless. While notification is down, the event waits in its durable queue (FR-NOT-05).
- Any further channel needs a new ADR.

## Consequences

- FR-ACC-03, FR-SUB-03, FR-NOT-02 and FR-NOT-03 are reworded for one channel, with their IDs and priorities
  unchanged. Core stores no contact data, which keeps personal data to a minimum (NFR-SEC-06).
- Preferences contain only the types of events of interest. There are no channel fields in
  `contracts/openapi/notification-v1.yaml`.
- Passengers see notifications only while the web app is open. This is accepted for the final delivery. The
  demo and end-to-end tests check the in-app list.
- Deleting notifications with the account is a deliberate limit on FR-HIS-01 for notifications. Retention ends
  with the account (FR-ACC-05, NFR-DAT-01). Tickets and validations are still kept against the anonymised
  account because occupancy and staff reporting use them. Notifications and subscriptions are useful only to
  the passenger. After deletion nobody can read them, and subscriptions show where a person travels.
- No new communication path is needed: web -> notification (REST) and core -> broker -> notification
  (events) already exist.
- The decision affects notification, core and web. The notification and core owners must approve it before
  this ADR becomes Accepted.

## Alternatives

- **Email.** Rejected for the final delivery. It needs contact data in core, a way to get that data to
  notification without a call to core, an external mail provider with its own secrets, and a test double for
  the end-to-end tests.
- **Web push or SMS.** Rejected for the same reasons, plus a third-party push or SMS service and registering
  each device.
- **WebSocket or SSE push as the only path.** Rejected because the system must keep working without
  WebSockets (invariant 8). Push may be added on top of polling.
- **A single in-app on/off channel switch in the preferences.** Rejected. Unsubscribing, or selecting no event
  types, already stops notifications, and a one-value channel list would add a field and tests with no
  behaviour behind them.
- **Keeping notifications and subscriptions against the anonymised account id after deletion.** Rejected: it
  keeps personal data that has no remaining purpose (NFR-SEC-06).
