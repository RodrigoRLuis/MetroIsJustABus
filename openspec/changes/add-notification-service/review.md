# Implementation Review

Evidence from commands run on 2026-11-15 on branch `feat/add-notification-service`, in a
`python:3.12-slim` container next to throwaway `postgres:17-alpine` and
`rabbitmq:4-management-alpine` containers, unless stated otherwise. "Suite" is
`python -m pytest` with `NOTIFICATION_TEST_DATABASE_URL` and `RABBITMQ_TEST_URL` set.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Whole backend suite passes with real PostgreSQL and RabbitMQ: 201 passed, 0 skipped | `python -m pytest -q` (dependencies set) | 0 | PASS |
| Same suite passes on Python 3.11, the CI version: 201 passed, 95% line coverage over shared, core, ticketing, notification | `python -m pytest -q --cov=shared --cov=core --cov=ticketing --cov=notification` in `python:3.11-slim` | 0 | PASS |
| Suite passes without any dependency: 109 passed, 92 skipped (the PostgreSQL and broker variants) | `python -m pytest -q` (variables unset) | 0 | PASS |
| Lint passes | `python -m ruff check shared core ticketing notification tests` | 0 | PASS |
| Planning artifacts and main specs are valid | `openspec validate --all --strict` | 0 | PASS |
| FR-SUB-01, FR-SUB-02, FR-SUB-03: subscriptions and preferences API, on in-memory and PostgreSQL repositories | `test_fr_sub_*` in `notification/tests/test_subscriptions_api.py` | 0 | PASS |
| NFR-SEC-01: missing, malformed, expired, wrongly signed and `alg=none` tokens are 401; staff role is 403; another passenger's subscription or notification is 404 | `test_nfr_sec_01_*`, `test_fr_sub_02_other_passengers_subscription_is_not_found`, `test_fr_not_06_other_passengers_notification_is_not_found` | 0 | PASS |
| NFR-COM-05: database unavailable is 503 `DEPENDENCY_UNAVAILABLE`, health still answers | `test_nfr_com_05_*` | 0 | PASS |
| FR-NOT-01, FR-NOT-02: direct and indirect matching, paused subscriptions, irrelevant events, channel and category preferences | `test_fr_not_01_*`, `test_fr_not_02_*` | 0 | PASS |
| FR-NOT-03: duplicate event, several matching subscriptions, failure midway, 8 concurrent processors and 2 concurrent claimers on PostgreSQL all yield one notification | `test_fr_not_03_*` | 0 | PASS |
| NFR-REL-06: stale update not notified, newer and unrelated updates notified | `test_nfr_rel_06_*` | 0 | PASS |
| FR-NOT-04, NFR-DAT-03: status and attempts recorded, backoff 1, 2, 4, 8 s, `failed` after the fourth retry, crash leaves `pending`, intervals unaffected by daylight saving and midnight | `test_fr_not_04_*` | 0 | PASS |
| FR-NOT-05: ack only after commit, failure leaves the event unacknowledged, malformed message rejected without its body in the logs, reconnect backoff with delivery continuing, existing queue adopted | `test_fr_not_05_*` in `notification/tests/test_worker.py` (fake broker) | 0 | PASS |
| FR-NOT-05 against a real broker and database: events published while no worker runs, one of them twice plus one malformed message, are each notified once and the queue ends empty | `test_fr_not_05_events_published_while_worker_down_are_notified` | 0 | PASS |
| FR-NOT-06, FR-HIS-01: history, pagination, single read, earlier notifications kept after later events and after unsubscribing | `test_fr_not_06_*`, `test_fr_his_01_*` | 0 | PASS |
| NFR-COM-03, NFR-TST-04: implemented routes equal documented routes, response bodies validate against the OpenAPI schemas, consumed-event schema agrees with the parser | `notification/tests/test_notification_contracts.py` | 0 | PASS |
| NFR-DEP-08: migrations apply once, are recorded, do not run twice when two processes start together, and a failed migration leaves nothing behind | `notification/tests/test_migrations.py` | 0 | PASS |
| Compose configuration is valid | `docker compose --env-file .env.example config -q` | 0 | PASS |
| Whole stack builds and starts; core, ticketing, notification and the databases report healthy, `notification-worker` runs, `/version` answers | `docker compose -p notif-full --env-file .env.example up --build -d`, `ps`, `curl localhost:8002/version` | 0 | PASS |
| End to end on the compose stack: 401 without token; subscribe to a line over REST; a `core.trip.cancelled` event naming that line, published to `core.events.v1`, appears as a `delivered` notification over REST; an event published while the worker is stopped is notified after it starts; the API answers 200 meanwhile | smoke script (subscribe with `curl`, publish with `pika` from the worker container, `docker compose stop/start notification-worker`) | 0 | PASS |
| CI workflow file is valid YAML and its backend commands pass locally | `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))"` plus the 3.11 run above | 0 | PASS |
| The changed CI workflow passes on GitHub Actions, including the new PostgreSQL and RabbitMQ service containers | Not run: the workflow triggers only on a pull request | N/A | DEFERRED |
| Notifications are produced from events that core really publishes | Not possible yet: core has no domain events or outbox dispatcher | N/A | DEFERRED |
| ADR-003 and ADR-004 are accepted by the team | Status Proposed; decided by the issue owner only | N/A | DEFERRED |

## Deferred claims and follow-up

- **CI on GitHub Actions.** Verified when the pull request is opened. If the RabbitMQ service
  container is not ready when tests start, add a wait step; the health option is already set.
- **Real core events.** Follow-up when core publishes disruption and network events: check them
  against `contracts/events/notification-consumed-event-v1.schema.json` and add a contract test on
  the producer side. Until then the consumer is verified with events built to that contract.
- **ADRs.** The core owner confirms or changes ADR-003 (tokens must carry `sub`, `role`, `exp`,
  HS256) and ADR-004 (events must name affected `line_ids`, `stop_ids`, `trip_ids`) in the pull
  request.

## Known limitations

- `in_app` is the only channel, so the retry path is exercised only by tests with a failing
  channel.
- The worker has no health endpoint or metrics; it logs connection state and every processed
  event.
- `notification.app` still runs on the Flask development server, as the other backends do.
- `migrate.main` and `worker.main` (process wiring) are covered by the compose smoke test, not by
  unit tests.

## Rework during implementation

- The consumed-event schema first declared `event_id` with `format: uuid`, which validators do not
  enforce by default; the contract test caught the mismatch with the parser and the schema now
  uses a pattern.
- A test that patched the shared in-memory repository leaked the patch into its own retry step;
  the test now removes the patch.
- pika logged every connection step at INFO without component or correlation id; found in the
  smoke test logs and silenced below WARNING.
- A ruff line-length finding in `notification/repository.py` was fixed.

## Coordination with `add-message-broker` (not merged)

- It renames the queue to `notification.core.events.v1` and declares it with dead-letter
  arguments. The worker adopts an existing queue without redeclaring it, so only the default of
  `NOTIFICATION_EVENTS_QUEUE` needs to change after it merges.
- Its `core.trip.cancelled.v1` schema forbids extra fields and has no `line_id` or `stop_ids`, so
  with it a cancellation reaches only trip subscribers. ADR-004 asks for those optional fields.
- Its envelope requires `correlation_id` to be a UUID and `producer` to be `core`; this consumer
  accepts both that and the looser envelope on `main`.
