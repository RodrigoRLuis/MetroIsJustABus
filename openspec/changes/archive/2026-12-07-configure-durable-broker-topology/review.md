# Implementation Review Evidence

## Runtime topology and routing

- Claim: Core routes events only to the assigned consumer queues, removes stale catch-all bindings, and preserves consumer isolation and dead-letter routing.
- Command: `python -m pytest -m integration` against disposable PostgreSQL and RabbitMQ Management services; hosted PR run [#47908408156](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47908408156)
- Exit code: 0
- Verdict: PASS — the local integration run reported 63 passed, 1 skipped, and 193 deselected. The hosted Backend Quality & Tests and OpenSpec Governance Validation jobs passed.
- Claim: A rejected delivery reaches the correct consumer DLQ without affecting the other consumer.
- Command: `python -m pytest -vv -q core/tests/integration/test_event_routing.py::test_nfr_rel_02_rejected_delivery_reaches_consumer_dlq` against RabbitMQ 4 Management
- Exit code: 0
- Verdict: PASS — 1 passed.
- Claim: Management API unavailability fails topology initialization before an event is published; expected 404 responses and non-retryable 4xx responses follow the specified behavior.
- Command: `python -m pytest -q core/tests/test_messaging.py`
- Exit code: 0
- Verdict: PASS — 3 passed, with URL and sleep functions stubbed/injected.

## Persistence across broker restart

- Claim: The persistent event and topology survive a real RabbitMQ restart with the named volume retained.
- Command: `python -m pytest -q core/tests/integration/test_event_routing.py::test_nfr_rel_02_persistent_event_survives_broker_restart` with the isolated Compose project and its four broker test environment variables
- Exit code: 0
- Verdict: PASS — 1 passed in 34.96s.
- Claim: The temporary broker can be stopped without removing its data volume.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-issue63-apply-20261207-2047 down`; `docker volume inspect broker-issue63-apply-20261207-2047_rabbitmq-data --format '{{.Name}}'`
- Exit code: 0
- Verdict: PASS — the container and network were removed; the named volume remained.

## Compose configuration and production prerequisite

- Claim: The committed example environment renders both Compose configurations.
- Command: `docker compose --env-file .env.example config`; `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml config`
- Exit code: 0
- Verdict: PASS.
- Claim: Compose rejects configuration when the required RabbitMQ username is absent.
- Command: `docker compose --env-file .issue63-empty-rabbitmq-user.env config`
- Exit code: 1
- Verdict: PASS — the error explicitly reports missing `RABBITMQ_DEFAULT_USER` (and other required values in the intentionally empty file).
- Claim: The production VM environment contains `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL`.
- Command: Recorded the authorized operator's confirmation, relayed by the user from PR #75; no environment values were requested or recorded.
- Exit code: N/A (human confirmation)
- Verdict: PASS — the operator confirmed both variable names are configured in `/opt/metroisjustabus/.env`.

## Operations documentation

- Claim: The runbook covers runtime ownership, event routing, DLX policy behavior, Management API failure behavior, production environment requirements, inspection/cleanup, and the #65 retry-policy boundary.
- Command: Reviewed `docs/broker-topology.md`.
- Exit code: 0
- Verdict: PASS.
- Claim: The documented exchange inspection command works against the test broker.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-issue63-apply-20261207-2047 exec rabbitmq rabbitmqctl list_exchanges -p / name type durable`
- Exit code: 0
- Verdict: PASS — the durable `core.events.v1` exchange was listed.
- Claim: The documented queue inspection command works against the test broker.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-issue63-apply-20261207-2047 exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged`
- Exit code: 0
- Verdict: PASS — durable primary, retry, and dead-letter queues were listed.
- Claim: The documented binding inspection command works against the test broker.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-issue63-apply-20261207-2047 exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments`
- Exit code: 0
- Verdict: PASS — the event routing bindings were listed.

## Integrated validation

- Claim: The CI-equivalent integration selection passes against disposable PostgreSQL and Management-enabled RabbitMQ services.
- Command: PowerShell equivalent of the Makefile `test-integration` target (GNU Make is unavailable); start `postgres:17-alpine` and `rabbitmq:4-management-alpine`, set the test database, AMQP, and Management API URLs, then run `python -m pytest -m integration`
- Exit code: 0
- Verdict: PASS — 63 passed, 1 skipped, 193 deselected. The restart test is opt-in and passed separately above. One Pika datetime deprecation warning was emitted.
- Claim: Ruff passes for the repository's Python sources.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
- Exit code: 0
- Verdict: PASS.
- Claim: Both production and integration Compose configurations validate.
- Command: `docker compose --env-file .env.example config`; `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml config`
- Exit code: 0
- Verdict: PASS.
- Claim: The platform-foundation delta is synchronized into the main spec, including both MODIFIED requirements and both ADDED requirements, with existing scenarios preserved and no delta-operation headers in the main spec.
- Command: Compared the delta at `openspec/changes/configure-durable-broker-topology/specs/platform-foundation/spec.md` with `openspec/specs/platform-foundation/spec.md`; `openspec validate --specs`
- Exit code: 0
- Verdict: PASS — 5 specs passed, 0 failed.
- Claim: The change and all OpenSpec artifacts pass strict validation.
- Command: `openspec validate configure-durable-broker-topology --strict`; `openspec validate --all --strict`
- Exit code: 0
- Verdict: PASS — 6 passed, 0 failed; no archive warning remains.
- Claim: Hosted CI validates the implementation and governance artifacts.
- Command: GitHub Actions PR run [#47908408156](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47908408156)
- Exit code: 0
- Verdict: PASS — Backend Quality & Tests, OpenSpec Governance Validation, frontend, and development container build/deploy checks passed; production deployment was skipped.

## Deferred scope

- Claim: Automatic retry timing, TTL, and retry limits are not implemented by this change.
- Command: Not run; these delivery semantics are assigned to follow-up issue #65.
- Exit code: N/A
- Verdict: DEFERRED — retry queues are provisioned, but automatic retry behavior must be designed and verified in #65.
