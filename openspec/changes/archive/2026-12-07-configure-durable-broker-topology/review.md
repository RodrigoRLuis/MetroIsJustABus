# Implementation Review Evidence

## Task 1.1: Declarative topology and publisher alignment

- Claim: The declarative RabbitMQ definitions are consistent with the current publisher, and the compose configuration includes the read-only broker configuration mounts while retaining the named data volume.
- Command: `python -m pytest tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example config`
- Exit code: 0
- Verdict: PASS

## Task 1.2: Publisher alignment

- Claim: The publisher uses the existing versioned exchange without declaring consumer-owned queues, and the topology consistency tests pass.
- Command: `python -m pytest tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS
- Command: `python -m ruff check core/messaging.py tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS

## Resolved rework

- Attempt: `python -m ruff check core/messaging.py tests/test_broker_topology.py`; exit code 1. Ruff found an import-order violation, which was corrected; the same command later passed.
- Attempt: `docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmq-diagnostics -q check_running; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_vhosts; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_users; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_queues name durable arguments messages_ready messages_unacknowledged`; exit code 64. RabbitMQ 4.4.0 remained unbooted with `management.load_definitions`; switching to the local-filesystem definitions backend and adding environment-driven user provisioning resolved startup.
- Attempt: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 up -d --force-recreate rabbitmq`; the container exited because `broker/start-with-user.sh` had CRLF line endings (`set: illegal option -`). The file was normalized to LF and the broker started successfully.
- Attempt: `$env:RABBITMQ_TEST_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_TEST_COMPOSE_PROJECT = 'metro-issue63-topology-20261205-1613'; python -m pytest -q tests/test_broker_topology.py`; exit code 1. The persistence assertion passed, but teardown tried to close the connection interrupted by the broker restart. The test now closes the connection before restart.
- Attempt: the same pytest command returned exit code 1 on a subsequent run because the prior interrupted run left one notification copy queued. The test now consumes both fan-out copies; only the leftover message in the isolated test broker was purged before the successful rerun.
- Attempt: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 exec rabbitmq rabbitmqctl list_bindings -p / source_name destination_name destination_type routing_key`; exit code 64. RabbitMQ 4.4 rejects `destination_type`; the runbook now uses `source_kind` and `destination_kind`.
- Scope decision: by user choice, removed the queue-level 5-second retry TTL; #65 owns retry timing, per-message expiration, and bounds.

## Task 1.1: Broker startup revalidation

- Claim: The broker now boots, imports the configured topology, and provisions the environment-configured user with `/` permissions without storing credentials in definitions.
- Command: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 config`
- Exit code: 0
- Verdict: PASS
- Claim: `.env.example` supplies the broker user and password used by startup provisioning, and its broker URL resolves in Compose.
- Command: `docker compose --env-file .env.example config`
- Exit code: 0
- Verdict: PASS
- Command: `docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmq-diagnostics -q check_running; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_users; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_permissions -p /; docker exec metro-issue63-topology-20261205-1613-rabbitmq-1 rabbitmqctl list_queues name durable arguments messages_ready messages_unacknowledged`
- Exit code: 0
- Verdict: PASS

## Task 2.1: Real-broker routing and isolation

- Claim: The independent fan-out, inactive-consumer isolation, and consumer-specific dead-letter integration tests pass against the dedicated RabbitMQ container.
- Command: `docker run --rm --network metro-issue63-topology-20261205-1613_app -e RABBITMQ_TEST_URL=amqp://metro:metro_dev_password@rabbitmq:5672/ -v "C:\Users\Amílcar\Desktop\SF-MI backend\MetroIsJustABus\tests:/app/tests:ro" -v "C:\Users\Amílcar\Desktop\SF-MI backend\MetroIsJustABus\broker:/app/broker:ro" metro-issue63-topology-20261205-1613-core:latest python -m pytest -q tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS (5 passed)

## Task 2.2: Restart persistence and operations documentation

- Claim: The persistent event survives a real RabbitMQ container restart, and all topology integration tests pass.
- Command: `$env:RABBITMQ_TEST_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_TEST_COMPOSE_PROJECT = 'metro-issue63-topology-20261205-1613'; python -m pytest -q tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS (6 passed)
- Claim: The integration-only Compose override starts the dedicated broker and waits for its readiness healthcheck.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p metro-issue63-topology-20261205-1613 up --detach --wait --wait-timeout 90 rabbitmq`
- Exit code: 0
- Verdict: PASS
- Claim: The documented exchange inspection command runs against the dedicated broker.
- Command: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 exec rabbitmq rabbitmqctl list_exchanges -p / name type durable`
- Exit code: 0
- Verdict: PASS
- Claim: The documented queue inspection command runs against the dedicated broker and confirms zero pending or unacknowledged messages.
- Command: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged`
- Exit code: 0
- Verdict: PASS
- Claim: The corrected documented binding inspection command runs and shows the configured bindings.
- Command: `docker compose --env-file .env.example -p metro-issue63-topology-20261205-1613 exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments`
- Exit code: 0
- Verdict: PASS

## Task 3.1: Final integration validation

- Claim: The documented integration suite passes against a fresh RabbitMQ volume with retry timing left to #65.
- Command: `$env:RABBITMQ_TEST_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_TEST_COMPOSE_PROJECT = 'broker-topology-test'; python -m pytest -q tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS (7 passed)
- Claim: Targeted Ruff checks pass.
- Command: `python -m ruff check core/messaging.py tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS
- Claim: The default Compose configuration is valid.
- Command: `docker compose --env-file .env.example config`
- Exit code: 0
- Verdict: PASS
- Claim: The integration-only Compose configuration is valid.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test config`
- Exit code: 0
- Verdict: PASS
- Claim: Strict OpenSpec validation passes.
- Command: `openspec validate configure-durable-broker-topology --strict`
- Exit code: 0
- Verdict: PASS
- Claim: The final tracked diff has no whitespace errors.
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS
- Claim: The documented exchange, queue, and binding inspection commands pass against the fresh test broker; both retry queues lack a queue-level TTL.
- Command: `docker compose --env-file .env.example -p broker-topology-test exec rabbitmq rabbitmqctl list_exchanges -p / name type durable`; `docker compose --env-file .env.example -p broker-topology-test exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged`; `docker compose --env-file .env.example -p broker-topology-test exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments`
- Exit code: 0 for each command
- Verdict: PASS

## Revised implementation evidence (2026-12-07)

This section supersedes the earlier topology and DLQ verdicts above, which describe the pre-review implementation.

### Task 1.1: Runtime event routing

- Claim: Runtime bindings match the event contracts, declare durable consumer destinations, and remove stale catch-all bindings idempotently.
- Command: `pytest -q tests/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (3 passed)
- Command: `$env:TEST_RABBITMQ_URL = 'amqp://test:test@127.0.0.1:53045/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:53044/api'; pytest -q core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (7 passed against a temporary RabbitMQ Management broker)

### Task 1.2: Dead-letter routing and legacy queues

- Claim: A delivered event rejected with requeue disabled reaches the correct consumer DLQ, without affecting the other consumer's primary or dead-letter queue.
- Command: `$env:TEST_RABBITMQ_URL = 'amqp://test:test@127.0.0.1:53045/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:53044/api'; pytest -q core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (7 passed against a temporary RabbitMQ Management broker)
- Claim: A legacy queue with incompatible declaration arguments fails topology initialization without deleting its queued message.
- Command: Same real-broker integration command above; test `test_nfr_dep_03_incompatible_legacy_queue_fails_without_data_loss`.
- Exit code: 0
- Verdict: PASS
- Claim: Targeted routing tests pass Ruff.
- Command: `ruff check core/messaging.py tests/test_event_routing.py core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS

### Rework during revised implementation

- Attempt: `pytest -q core/tests/integration/test_event_routing.py`; exit code 1. RabbitMQ's Management API reported its implicit `x-queue-type=classic` alongside queue arguments, and the initial DLQ assertion raced asynchronous dead-letter routing. The preflight now ignores only that compatible default, and the test retries bounded AMQP reads without sleeping.
- Verification: The DLQ test passed five consecutive real-broker runs; the complete integration file then passed with 7 tests.
- Attempt: `ruff check core/messaging.py tests/test_event_routing.py core/tests/integration/test_event_routing.py`; exit code 1 for E501. The error-message line was wrapped; the same command later passed.

### Task 1.3: Compose and environment configuration

- Claim: Core receives the internal Management API URL; Compose provisions RabbitMQ credentials from `RABBITMQ_PASSWORD`, retains `rabbitmq-data`, and no longer imports broker definitions or runs a user-bootstrap script. The integration override exposes the Management API only on its test port.
- Command: `pytest -q tests/test_broker_topology.py::test_nfr_dep_03_runtime_topology_configuration`
- Exit code: 0
- Verdict: PASS (1 passed)
- Command: `docker compose --env-file .env.example config -q`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml config -q`
- Exit code: 0
- Verdict: PASS
- Command: `ruff check tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS

### Task 2.1: CI real-broker routing and DLQ tests

- Claim: CI config uses a Management-enabled RabbitMQ service, sets both broker URLs and `CI=true`, and the routing/DLQ suite runs as integration tests against a real broker.
- Command: `$env:CI = 'true'; $env:TEST_RABBITMQ_URL = 'amqp://test:test@127.0.0.1:53045/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:53044/api'; python -m pytest -q core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (7 passed against the local RabbitMQ Management broker; CI workflow itself was not run on GitHub in this session)
- Command: `python -m pytest -q tests/test_broker_topology.py`
- Exit code: 0
- Verdict: PASS (2 passed; includes CI service configuration assertions)
- Command: `ruff check tests/test_broker_topology.py core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS
- Command: `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml', encoding='utf-8')); print('workflow YAML parsed')"`
- Exit code: 0
- Verdict: PASS
- Claim: Missing `TEST_RABBITMQ_URL` fails under `CI=true` instead of skipping the real-broker tests.
- Command: `$env:CI = 'true'; Remove-Item Env:TEST_RABBITMQ_URL; python -m pytest -q core/tests/integration/test_event_routing.py::test_nfr_com_02_trip_scheduled_routed_to_ticketing_only`
- Exit code: 1 (expected)
- Verdict: PASS — pytest reports `TEST_RABBITMQ_URL is not set` during fixture setup; the integration test does not silently skip.

### Task 2.2: Opt-in broker restart persistence

- Claim: Without `RABBITMQ_TEST_COMPOSE_PROJECT`, the routing and DLQ tests still run while only the broker-restart test is skipped.
- Command: `$env:CI = 'true'; $env:TEST_RABBITMQ_URL = 'amqp://test:test@127.0.0.1:53045/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:53044/api'; Remove-Item Env:RABBITMQ_TEST_COMPOSE_PROJECT -ErrorAction SilentlyContinue; python -m pytest -q core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (7 passed, only the opt-in restart test skipped)
- Claim: A persistent event and the exchanges, queues, and event routing survive an actual broker restart with the named volume retained.
- Command: `$env:CI = 'true'; $env:TEST_RABBITMQ_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:15673/api'; $env:RABBITMQ_TEST_COMPOSE_PROJECT = 'miju-issue63-restart-20261207-7f3b'; python -m pytest -q core/tests/integration/test_event_routing.py::test_nfr_rel_02_persistent_event_survives_broker_restart`
- Exit code: 0
- Verdict: PASS (1 passed; the test checks persisted messages and passively verifies topology before routing a new event without redeclaration)
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p miju-issue63-restart-20261207-7f3b up --detach --wait --wait-timeout 90 rabbitmq`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p miju-issue63-restart-20261207-7f3b ps`
- Exit code: 0
- Verdict: PASS (RabbitMQ healthy after restart)
- Command: `docker volume inspect miju-issue63-restart-20261207-7f3b_rabbitmq-data --format '{{.Name}}'`
- Exit code: 0
- Verdict: PASS (named volume exists after restart)

### Task 3.1: Broker operations documentation

- Claim: `docs/broker-topology.md` describes runtime ownership, contract-specific bindings, Management API DLX policies, fail-fast/manual migration for legacy queues, the #65 retry boundary, and safe inspection/cleanup.
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS
- Claim: The runtime topology was initialized on the dedicated test broker before running every documented inspection command.
- Command: `$project = 'miju-issue63-restart-20261207-7f3b'; $env:PYTHONPATH = 'shared;core;ticketing;notification'; $env:RABBITMQ_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:15673/api'; python -c "import pika; from core.messaging import EventPublisher; c=pika.BlockingConnection(pika.URLParameters('amqp://metro:metro_dev_password@127.0.0.1:5673/')); EventPublisher(c).declare_topology(); c.close()"`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_exchanges -p / name type durable`
- Exit code: 0
- Verdict: PASS (all expected runtime exchanges listed as durable)
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_queues -p / name durable arguments messages_ready messages_unacknowledged`
- Exit code: 0
- Verdict: PASS (six expected durable queues listed)
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p $project exec rabbitmq rabbitmqctl list_bindings -p / source_name source_kind destination_name destination_kind routing_key arguments`
- Exit code: 0
- Verdict: PASS (event-specific bindings listed; no catch-all binding)
- Attempt: The initial topology setup command exited 1 because direct Python invocation lacked `PYTHONPATH` and could not import `platform_common`. Setting `PYTHONPATH=shared;core;ticketing;notification` fixed the test command; all three documented inspection commands then passed.

### Task 4.1: Final validation

- Claim: The CI-equivalent full test suite passes against disposable PostgreSQL and RabbitMQ Management services.
- Command: `$env:CI = 'true'; $env:TEST_POSTGRES_URL = 'postgresql://postgres:postgres@127.0.0.1:55432/postgres'; $env:TEST_RABBITMQ_URL = 'amqp://test:test@127.0.0.1:55672/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:55673/api'; python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`
- Exit code: 0
- Verdict: PASS (253 passed, 1 skipped; the skipped test is the explicit broker-restart opt-in, which passed separately; one Pika datetime deprecation warning)
- Claim: Full backend Ruff and both Compose configurations validate.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example config -q`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml config -q`
- Exit code: 0
- Verdict: PASS
- Claim: The active change and all OpenSpec artifacts pass strict validation.
- Command: `openspec validate configure-durable-broker-topology --strict`
- Exit code: 0
- Verdict: PASS (OpenSpec reports an informational note that the already-synchronized ADDED requirement exists in the main spec; archive with `--skip-specs`)
- Command: `openspec validate --all --strict`
- Exit code: 0
- Verdict: PASS (6 items passed; same informational note)
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS
- Attempt: `make test-integration` could not run because GNU Make is not installed on this Windows machine. The disposable services were started directly with Docker and the full CI pytest command above passed.
- Attempt: The first full pytest collection stopped because the local environment lacked `openapi-spec-validator` from `core/requirements.txt`; the next attempt also exposed missing `yoyo-migrations`. Both pinned project dependencies were installed and the complete suite then passed.

### Task 4.2: Final review and deferred delivery semantics

- Claim: A delivery rejected by its consumer with `requeue=False` reaches the matching DLQ; direct publishing to the DLX is not used as evidence.
- Command: `$env:CI = 'true'; $env:TEST_RABBITMQ_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:15673/api'; Remove-Item Env:RABBITMQ_TEST_COMPOSE_PROJECT -ErrorAction SilentlyContinue; python -m pytest -q core/tests/integration/test_event_routing.py::test_nfr_rel_02_rejected_delivery_reaches_consumer_dlq`
- Exit code: 0
- Verdict: PASS (the actual reject-to-DLQ integration test passed; the full seven-test routing/DLQ suite also passed against the real broker)
- Claim: Automatic retry, backoff, TTL, and retry limits are not provided by this change.
- Command: Not run; these semantics are explicitly out of scope for this change.
- Exit code: N/A
- Verdict: DEFERRED — retry timing, per-message expiration, and bounds belong to issue #65; retry queues may retain messages until that policy is implemented.
- Claim: GitHub-hosted CI execution was not triggered from this local work session.
- Command: Not run; run the workflow after pushing the branch or opening/updating the PR.
- Exit code: N/A
- Verdict: DEFERRED — local full-suite execution and workflow configuration checks passed; confirm the hosted Actions result before merge.

## Hosted CI follow-up (2026-12-07)

- Attempt: GitHub Actions run [#64](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47900589367) failed with 252 passed, 1 failed, and 1 skipped. `test_nfr_dep_03_incompatible_legacy_queue_fails_without_data_loss` failed during setup: the `broker_url` fixture had already declared the primary queue without arguments, so the test could not redeclare it with `x-dead-letter-exchange`. RabbitMQ returned `PRECONDITION_FAILED` before the topology compatibility check ran.
- Change: the broker fixture now leaves the Core topology undeclared after reset. Each test initializes the topology through the operation it exercises, allowing the legacy-queue test to create its incompatible queue independently.
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test up --detach --wait --wait-timeout 90 rabbitmq`
- Exit code: 0
- Verdict: PASS (RabbitMQ became healthy)
- Command: `$env:TEST_RABBITMQ_URL = 'amqp://metro:metro_dev_password@127.0.0.1:5673/'; $env:RABBITMQ_URL = $env:TEST_RABBITMQ_URL; $env:RABBITMQ_MANAGEMENT_URL = 'http://127.0.0.1:15673/api'; $env:RABBITMQ_TEST_COMPOSE_PROJECT = 'broker-topology-test'; python -m pytest -q core/tests/integration/test_event_routing.py`
- Exit code: 0
- Verdict: PASS (8 real-broker integration tests passed; one Pika datetime deprecation warning)
- Command: `docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.integration.yml -p broker-topology-test down`
- Exit code: 0
- Verdict: PASS
- Claim: GitHub-hosted CI passes with the fixture correction.
- Command: Not run; push the correction and wait for the pull-request workflow.
- Exit code: N/A
- Verdict: DEFERRED — local real-broker tests pass; hosted CI must be rerun before merge.
