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
