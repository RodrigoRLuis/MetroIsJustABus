# Tasks

## 1. Declarative RabbitMQ topology and Compose wiring

- [x] 1.1 Create `infra/rabbitmq/definitions.json` and `infra/rabbitmq/rabbitmq.conf` defining `core.events.v1`, consumer retry/dead-letter exchanges, durable primary/retry/dead-letter queues, per-event bindings matching `contracts/events/`, and dead-letter policies; verify `tests/test_event_routing.py` confirms `definitions.json` bindings match `contracts/events/` `x-consumers` (Refs: NFR-COM-02, NFR-COM-03, NFR-DEP-03, TD-001). The `rabbitmq.conf` part is superseded by 1.3.
- [x] 1.2 Mount `infra/rabbitmq/rabbitmq.conf` and `infra/rabbitmq/definitions.json` in `docker-compose.yml` (and update `docker-compose.integration.yml`, `.github/workflows/ci-cd.yml`, and `.env.example` as needed); verify `docker compose --env-file .env.example config` and `tests/test_broker_topology.py` pass (Refs: NFR-DEP-03, TD-001). Superseded by 1.3: no file is mounted into `rabbitmq` any more.
- [x] 1.3 Rework after the CI deployment job failed (`rabbitmq` unhealthy: boot import skips creating the user from the environment): remove `infra/rabbitmq/rabbitmq.conf`, add `infra/rabbitmq/load-definitions.sh` and the one-off `rabbitmq-definitions` Compose step that `core` and `notification-worker` wait for (after merging main, where `notification-worker` took over event consumption from `notification`), and run the same script in CI; verify `tests/test_broker_topology.py`, `docker compose --env-file .env.example config -q` and a live broker plus loader run (Refs: NFR-DEP-03, TD-001)
- [x] 1.4 Review follow-up: load the definitions in `make test-integration` with the same script, make the script use `curl` when the host has no `wget`, and give the failure scenarios real tests: `test_nfr_com_04_unroutable_mandatory_publish_fails` through `EventPublisher`, `test_nfr_com_02_stale_catchall_binding_is_removed` and `test_nfr_dep_03_incompatible_existing_queue_is_left_untouched` through `load-definitions.sh`; verify `python -m pytest -m integration` against a broker loaded by the script (Refs: NFR-COM-02, NFR-COM-04, NFR-DEP-03, TD-001, TD-002)

## 2. Core publisher simplification (`mandatory=True`)

- [x] 2.1 Remove `EventPublisher.declare_topology`, `_remove_catch_all`, `RabbitMQManagementApi`, and `RABBITMQ_MANAGEMENT_URL` from `core/messaging.py`, and update `EventPublisher.publish` to use `mandatory=True` with publisher confirms; verify `core/tests/test_messaging.py` passes including `test_nfr_com_04_unroutable_mandatory_publish_fails` (Refs: NFR-COM-02, NFR-COM-04, NFR-REL-02, TD-002)
- [x] 2.2 Update `core/tests/integration/test_event_routing.py` to test against the declarative RabbitMQ topology without calling `declare_topology()` and verify routing, DLQ isolation, broker restart persistence, and `mandatory=True` failure behavior pass (Refs: NFR-COM-02, NFR-REL-02, TD-001, TD-002)

## 3. Documentation and review

- [x] 3.1 Update `docs/broker-topology.md` to document declarative RabbitMQ topology ownership, `mandatory=True` publishing, and manual cleanup of legacy `#` bindings; verify `git diff --check` and `python -m ruff check` pass (Refs: NFR-COM-04, NFR-DEP-03, TD-001, TD-002)
- [x] 3.2 Write `openspec/changes/migrate-declarative-broker-topology/review.md` recording command, exit code, and `PASS` or `DEFERRED` verdict (with rationale and follow-up for any deferred claim) for every verification claim, and verify `openspec validate migrate-declarative-broker-topology --strict` passes (Refs: NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-REL-02, NFR-DEP-03)

## Workflow follow-up

- Archive the change with `/openspec-archive-change` as the last commit of the implementation PR after all tasks are complete and `review.md` verdicts are `PASS` or `DEFERRED`.
