# Proposal

## Why

Core writes every event to `outbox_events` in the state change's transaction (`core/outbox.py`). Since
`add-event-delivery-retries` (#122, on `main` since 2026-12-08), the `core-dispatcher` process publishes those rows:
in `occurred_at` order, one row per transaction with `FOR UPDATE SKIP LOCKED`, persistent, mandatory and
confirmed, with `message_id = event_id`. #114 moved the broker topology to declarative definitions and closed #111.
This branch is stacked on `feat/add-disruption-management` (#116) and has none of that yet.

FEAT-CORE-07 (issue #54) is still open, and three gaps remain:

- **One process per job does not scale.** Core needs more periodic work: the outbox purge now, audit anonymisation
  in FEAT-CORE-08, and rolling trip generation later (`add-schedules-and-trips` TD-010). The dispatcher exits after
  its retries run out, so any job sharing its process would stop with it.
- **The outbox has no lifecycle.** Published rows are kept forever, and #122 TD-008 deferred the cleanup. A single
  90-day publication or line cancellation writes thousands of rows. NFR-DAT-01 asks for a retention policy for
  every type of data, and core has none written down.
- **Acceptance evidence is missing.** The `review.md` files of `add-network-management`, `add-schedules-and-trips`
  and `add-disruption-management` defer "events reach the broker and their consumers" to FEAT-CORE-07. Nobody has
  closed those claims against a running relay.

Requirements: FR-NET-06 (Must), FR-DIS-06 (Must), NFR-REL-02 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must),
NFR-AVL-02 (Must), NFR-AVL-04 (Should), NFR-OBS-01 (Must), NFR-OBS-04 (Must), NFR-DAT-01 (Must)

## What Changes

- **Merge `origin/main` first.** It brings the dispatcher, `platform_common.heartbeat`, the declarative topology,
  migration `009_outbox_dispatch` and the platform-foundation requirements of #122. This change builds on them.
- **`core-worker` replaces `core-dispatcher`.** `python -m core.worker` runs a list of periodic tasks, each with its
  own interval, backoff and error handling. A failing or crashing task never delays or stops another, and the
  process no longer exits when publishing keeps failing. It reports unhealthy through the shared heartbeat while
  any task keeps failing, and healthy again once that task succeeds. ADR 013 records this.
- **Outbox relay task.** It reuses the dispatcher's logic. #122's ordering rule is kept on purpose: a failing event
  holds back every later event, because skipping it would reorder or silently drop events. A run publishes at
  most 100 events, so other tasks get their turn during a large backlog. After a failure the relay retries after
  1, 2, 4 and 8 s, then every 8 s, instead of exiting. On its first start the worker publishes every pending row,
  old ones included.
- **Message type.** Published messages also carry `type = event_type`. `message_id`, `correlation_id` and
  persistence already come from #122.
- **Outbox purge task, hourly.** It deletes published events older than 7 days, in batches, and never deletes an
  unpublished event. Migration `011_outbox_retention` adds a partial index on `published_at` for the published
  rows. It is additive and has a rollback.
- **Publishing lag warning.** The relay logs a warning, with the oldest pending event's `event_id` and
  `correlation_id`, when that event is more than 60 s old. Logs never contain event data.
- **`docs/data-retention.md`.** Core's retention table: what closes each type of data, how long it is kept, what
  happens at the end, what enforces it, and why.
- **Acceptance and failure tests** named after FR-NET-06, FR-DIS-06 and NFR-REL-02, against real PostgreSQL and
  RabbitMQ. `review.md` closes the DEFERRED delivery claims of the three earlier changes.
- **Out of scope:**
  - broker topology, `infra/rabbitmq/definitions.json` and the "Per-consumer event routing" requirement;
  - per-event backoff that lets later events overtake a failing one (rejected: see design TD-002);
  - audit anonymisation (FEAT-CORE-08) and rolling trip generation (#100), which become later tasks of
    `core-worker`;
  - the cost of validating each event in `Outbox.append`, a follow-up of `add-disruption-management`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`:
  - ADDED: core's background worker and task isolation, outbox retention, outbox publishing observability, and
    the event type as the message type of each published event.
  - MODIFIED: "Publish committed events from the outbox" adds scenarios for network events, a failed event
    holding back later ones, two concurrent publishers and the existing backlog. "Bounded retries
    when publishing the outbox" keeps retrying every 8 s instead of exiting.

## Impact

- **Owner:** core. No other component changes code. Ticketing has no consumer yet. Notification consumes the
  events (#122, #120).
- **Code:** new `core/worker.py` (scheduler and entry point), `core/relay.py` (the dispatcher's publish logic as a
  task) and `core/outbox_purge.py`; `core/dispatcher.py` is removed. `core/outbox.py` gains the purge and
  oldest-pending queries. `core/messaging.py` adds `type` to the message properties.
- **Contracts:** none. The event envelope and `contracts/events/*.schema.json` do not change, and the AMQP `type`
  property is not part of the contract.
- **Events:** every `core.*` event type is published, and none is added or changed.
- **Migration:** `core/migrations/011_outbox_retention.sql` and its rollback. The number follows
  `010_disruption_registration`. `core_app` already has `DELETE` on `outbox_events` (migration 002).
- **Deployment:**
  - `docker-compose.yml`: the `core-dispatcher` service becomes `core-worker`, with the same image,
    `CORE_DATABASE_URL`, `RABBITMQ_URL`, dependencies and heartbeat healthcheck.
  - `.env.example`: no new variable. `RABBITMQ_MANAGEMENT_URL` is not needed by core since #114.
  - `.github/workflows/ci-cd.yml`: the production `up` and its rollback add `--remove-orphans`, so that the old
    `core-dispatcher` container does not keep running next to `core-worker`.
- **Prerequisite for deploying:** #120 (notification accepts `core.schedule.*` version 2) is merged. Otherwise
  schedule events go to notification's dead-letter queue.
- **Tests:**
  - unit tests of the scheduler, relay and purge, with an injected clock and a fake publisher;
  - integration tests against real PostgreSQL and RabbitMQ;
  - the end-to-end test core → broker → notification, moved to the worker;
  - `tests/test_deployment_config.py` and `tests/test_broker_topology.py` updated for the service name;
  - two #122 tests that assert the exit are rewritten, recorded in `review.md`.
- **Documents:**
  - `docs/adr/013-core-background-worker.md` and `docs/data-retention.md`, both new;
  - `docs/broker-topology.md`: only its publishing and operations section (service name, no exit, health). The
    topology text is unchanged.
