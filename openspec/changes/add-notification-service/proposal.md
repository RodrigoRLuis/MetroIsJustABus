# Proposal

## Why

The notification component is an empty skeleton: it exposes `/health` and `/version`, holds one
`processed_events` table and has no worker, no domain data and no API. Passengers therefore cannot
subscribe to a line, stop or trip, and a disruption or network change published by core reaches
nobody. This change makes the component do its job, so that the event path
`core -> broker -> notification` ends in a notification a passenger can read, and so that the
remaining notification work can be tracked as sub-issues against a working baseline.

Requirements: FR-SUB-01 (Must), FR-SUB-02 (Must), FR-SUB-03 (Must), FR-NOT-01 (Must), FR-NOT-02 (Must),
FR-NOT-03 (Must), FR-NOT-04 (Should), FR-NOT-05 (Must), FR-NOT-06 (Should), FR-HIS-01 (Must),
NFR-ARC-04 (Must), NFR-AVL-01 (Must), NFR-AVL-04 (Should), NFR-COM-03 (Must), NFR-COM-05 (Must),
NFR-COM-06 (Must), NFR-REL-01 (Must), NFR-REL-06 (Should), NFR-SEC-01 (Must), NFR-SEC-08 (Must),
NFR-DAT-01 (Must), NFR-DAT-03 (Must), NFR-DEP-08 (Should), NFR-TST-01 (Must), NFR-TST-02 (Must),
NFR-TST-04 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must)

## What Changes

- Passengers manage subscriptions to a line, a stop or a trip, and their notification preferences
  (enabled channels, event categories of interest), through a REST API scoped to their own account.
- A notification worker consumes core events from RabbitMQ, deduplicates them, ignores stale
  updates, matches each relevant change against subscriptions (directly and indirectly) and creates
  at most one notification per passenger, change and channel.
- Notifications are delivered through the passenger's enabled channels, with a recorded delivery
  status and bounded retries with backoff. This change ships one channel, `in_app`; other channels
  plug into the same delivery path later.
- Passengers consult their notification history and the delivery status of each notification
  through the REST API.
- The notification database gets its domain tables and an automated, versioned migration runner.
- Every passenger endpoint verifies a JWT and the `passenger` role inside the notification service.
- Three open project decisions are settled and recorded as ADRs: how notification gets the
  line, stop and trip relations it needs (carried in core events), which channels exist now
  (`in_app` only, so no contact data is needed yet), and how services verify the JWT (HS256 with a
  shared secret).
- Out of scope: time-window restrictions (FR-SUB-04, Could), email or push channels, the web
  screens that call this API, and the production of events in core.

## Capabilities

### New Capabilities

- `subscriptions`: passenger subscriptions to a line, stop or trip, and notification preferences
  (FR-SUB).
- `notifications`: consuming core events, matching them to subscribers, deduplicated delivery with
  retries, and notification history and status (FR-NOT, and FR-HIS for notification data).

### Modified Capabilities

None. `platform-foundation` already requires duplicate-safe event consumption and forbids
notification from calling core; this change builds on those requirements without changing them.

## Impact

- **Owning component:** `notification` owns both capabilities, their data and their API.
- **Other components:**
  - `core` (producer): no code change here, but notification relies on core events carrying the
    affected `line_ids`, `stop_ids` and `trip_ids` in `data`. That expectation is an interface
    agreement and needs the core owner's approval.
  - `web`: no code change here; it gains the API it will call for subscriptions, preferences and
    notification history.
  - `ticketing`: not affected.
- **Contracts:** `contracts/openapi/notification-v1.yaml` gains the subscription, preference and
  notification endpoints. New `contracts/events/notification-consumed-event-v1.schema.json`
  states the fields of a core event that notification reads. The in-flight `add-message-broker`
  change adds per-event schemas for the same events; the two must be reconciled when it merges
  (its `core.trip.cancelled` needs optional `line_id` and `stop_ids`).
- **Events:** consumes every `core.*` event from exchange `core.events.v1` through the durable
  notification queue. Publishes none.
- **Migrations:** `notification/migrations/002_notification_service.sql` (additive: subscriptions,
  preferences, notifications, event subjects) and a migration runner with a `schema_migrations`
  table.
- **Deployment configuration:** `docker-compose.yml` gains a `notification-worker` service built
  from the notification image, and both notification services run migrations at startup.
  `.env.example` gains `JWT_SECRET` and the notification worker settings. The CI workflow installs
  the notification requirements and provides PostgreSQL and RabbitMQ to the backend test job.
- **Tests:** unit tests for services, integration tests against real PostgreSQL and RabbitMQ,
  contract tests for the OpenAPI document and the consumed-event schema, acceptance tests named
  after each FR, and failure tests (duplicate event, stale event, broker down, database failure
  mid-processing, worker restart, delivery failure and exhaustion).
- **Documents:** `docs/adr/003-jwt-verification.md`, `docs/adr/004-notification-data-and-channels.md`,
  `docs/notification-service.md` (runbook) and the README.
