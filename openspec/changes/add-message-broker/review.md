# Implementation Review: add-message-broker

## Evidence

### Task 1.1: Event contracts and envelope validation
- **Claim:** Added `contracts/events/envelope.schema.json`, `core.trip.cancelled.v1.schema.json`, and `core.disruption.changed.v1.schema.json`, and verified schema compliance with valid payloads and rejection of invalid payloads.
- **Command:** `pytest tests/test_contracts.py -v`
- **Exit code:** 0
- **Verdict:** PASS

### Task 1.2: Architecture Decision Record
- **Claim:** Wrote `docs/adr/003-rabbitmq-event-messaging.md` recording RabbitMQ, durable topic exchange `core.events.v1`, per-consumer durable queues, dead-letter routing, and rejected alternatives.
- **Command:** `Test-Path docs\adr\003-rabbitmq-event-messaging.md`
- **Exit code:** 0
- **Verdict:** PASS

### Task 2.1: Declarative topology configuration
- **Claim:** Created `infra/rabbitmq/definitions.json` and `infra/rabbitmq/rabbitmq.conf` with topic exchanges, per-consumer queues, and DLQs automatically imported into RabbitMQ.
- **Command:** `docker compose exec rabbitmq rabbitmqctl list_exchanges name type durable`
- **Exit code:** 0
- **Verdict:** PASS

### Task 2.2: Broker deployment in Docker Compose
- **Claim:** Configured RabbitMQ service with persistent named volume `rabbitmq-data`, environment variables in `.env.example`, health checks, and verified consumer and DLQ durability.
- **Command:** `docker compose exec rabbitmq rabbitmqctl list_queues name durable`
- **Exit code:** 0
- **Verdict:** PASS

### Task 2.3: Message broker operational runbook
- **Claim:** Wrote `docs/message-broker.md` documenting startup, connection, topology, verification commands, and rollback procedures.
- **Command:** `Test-Path docs\message-broker.md`
- **Exit code:** 0
- **Verdict:** PASS

## AI usage

- **Agent / Assistant:** Antigravity (Google DeepMind)
- **Model:** Gemini 3.8 Flash (High)
- **Delegated work:** Schema authoring, test design, and contract verification
- **Human interventions:** Workflow planning gate review and branch direction
- **Validation failures and rework:** CI initially failed because `jsonschema` was missing from `core/requirements.txt`; the dependency was added and the CI-equivalent checks were rerun successfully.

## Verification run — 2026-11-14

### Automated checks

- **Claim:** The change artifacts satisfy the repository's strict OpenSpec validation rules.
  - **Command:** `openspec validate add-message-broker --strict`
  - **Exit code:** 0
  - **Verdict:** PASS
- **Claim:** Contract, messaging, and repository test suites pass.
  - **Command:** `pytest tests/test_contracts.py tests/test_messaging.py -v`
  - **Exit code:** 0
  - **Result:** 7 passed
  - **Verdict:** PASS
- **Claim:** The complete configured pytest suite passes.
  - **Command:** `pytest -v`
  - **Exit code:** 0
  - **Result:** 13 passed
  - **Verdict:** PASS
- **Claim:** Docker Compose configuration is syntactically valid.
  - **Command:** `docker compose config`
  - **Exit code:** 0
  - **Verdict:** PASS

### Live broker checks

- **Claim:** RabbitMQ is running and healthy.
  - **Command:** `docker compose ps; docker compose exec -T rabbitmq rabbitmq-diagnostics -q ping`
  - **Exit code:** 0
  - **Result:** RabbitMQ reported `healthy`; ping succeeded.
  - **Verdict:** PASS
- **Claim:** The live topology implements the approved dead-letter exchange name `core.events.dlx`.
  - **Command:** `docker compose exec -T rabbitmq rabbitmqctl list_exchanges name type durable`
  - **Exit code:** 0
  - **Result:** The configured exchange `core.events.dlx` is present and durable.
  - **Verdict:** PASS
- **Claim:** `test_nfr_rel_04_broker_restart_persistence` verifies messages survive an actual broker restart.
  - **Command:** `pytest tests/test_messaging.py::test_nfr_rel_04_broker_restart_persistence -v`
  - **Exit code:** 0
  - **Result:** The test restarts the RabbitMQ Compose service and retrieves the unacknowledged message after recovery.
  - **Verdict:** PASS

### Verification outcome

The implementation is ready for final OpenSpec validation after the full test suite is rerun.

## Verification run — 2026-11-15

- **Claim:** External schema references resolve to the committed envelope filename.
  - **Command:** `pytest tests/test_contracts.py -v`
  - **Exit code:** 0
  - **Result:** 2 passed.
  - **Verdict:** PASS
- **Claim:** Consumer acknowledgements, rejection, and poison-message dead-letter routing are implemented and tested.
  - **Command:** `pytest tests/test_messaging.py -v`
  - **Exit code:** 0
  - **Result:** 7 passed; RabbitMQ poison-message test reached `ticketing.core.events.dead`.
  - **Verdict:** PASS
- **Claim:** Consumer lint checks pass after adding broker acknowledgement handling.
  - **Command:** `python -m ruff check shared core ticketing notification tests`
  - **Exit code:** 0
  - **Verdict:** PASS
- **Claim:** The RabbitMQ healthcheck validates both broker ping and required consumer queues.
  - **Command:** `docker compose config`
  - **Exit code:** 0
  - **Verdict:** PASS
- **Claim:** The CI-equivalent dependency, coverage, test, and lint checks pass.
  - **Command:** `python -m pip install -r core\requirements.txt; python -m pip install pytest-cov typeguard; python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification; python -m ruff check shared core ticketing notification tests`
  - **Exit code:** 0
  - **Result:** 13 passed, 79% total coverage, and all lint checks passed.
  - **Verdict:** PASS
