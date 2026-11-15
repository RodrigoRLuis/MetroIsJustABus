# Tasks

## 1. Contracts and architecture record

- [x] 1.1 Add `contracts/events/envelope.schema.json` and initial domain schemas (`core.trip.cancelled.v1.schema.json`, `core.disruption.changed.v1.schema.json`); verify valid and invalid event payloads with contract test `test_nfr_com_03_event_contract_validation` in `tests/test_contracts.py` (Refs: NFR-COM-03, NFR-COM-04, TD-002)
- [x] 1.2 Write ADR `docs/adr/003-rabbitmq-event-messaging.md` recording RabbitMQ, durable topic exchange `core.events.v1`, per-consumer durable queues, dead-letter routing, and rejected alternatives (Refs: NFR-COM-02, NFR-COM-04, TD-001)

## 2. Broker deployment and topology

- [x] 2.1 Add declarative RabbitMQ topology in `infra/rabbitmq/definitions.json` (and `infra/rabbitmq/rabbitmq.conf`) configuring topic exchange `core.events.v1`, consumer queues `ticketing.core.events.v1` and `notification.core.events.v1`, retry routing through dead-letter exchange `core.events.dlx`, and dead-letter queues `*.dead`; verify topology import without manual commands (Refs: NFR-COM-02, NFR-DEP-01, NFR-DEP-03, TD-001)
- [x] 2.2 Configure RabbitMQ in `docker-compose.yml` with persistent named volume `rabbitmq-data`, environment variables in `.env.example`, and health/readiness checks; verify `docker compose ps` reports rabbitmq healthy and queues durable (Refs: NFR-AVL-04, NFR-OBS-04, NFR-REL-04, NFR-DEP-01, NFR-DEP-03, TD-004)
- [x] 2.3 Write message broker operational runbook `docs/message-broker.md` documenting connection settings, queue ownership, retry/DLQ retention, and rollback steps; verify all documented development commands match Compose configuration (Refs: NFR-COM-04, NFR-DEP-03, NFR-OBS-04, TD-004)

## 3. Messaging implementation and verification

- [x] 3.1 Update `core/messaging.py` with publisher confirms, bounded retries (50 ms, 100 ms), and persistent delivery mode; verify with unit test `test_nfr_rel_02_outbox_and_publisher_confirms` in `tests/test_messaging.py` (Refs: NFR-COM-05, NFR-REL-01, NFR-REL-02, TD-003)
- [x] 3.2 Add integration test `test_nfr_com_02_dual_queue_event_delivery` in `tests/test_messaging.py` verifying publishing a valid event delivers to both consumer queues through real RabbitMQ without direct service calls (Refs: NFR-COM-02, NFR-COM-04, TD-001, TD-005)
- [x] 3.3 Add failure tests in `tests/test_messaging.py`: `test_nfr_com_06_duplicate_event_handling` for duplicate `event_id` idempotency, `test_nfr_avl_02_consumer_queue_isolation` for consumer failure isolation, `test_nfr_rel_06_consumer_ack_and_reject` for explicit broker acknowledgements and rejection, `test_nfr_rel_06_poison_message_routes_to_dead_letter_queue` for poison-message routing, and `test_nfr_rel_04_broker_restart_persistence` verifying unacknowledged messages survive broker restart (Refs: NFR-AVL-02, NFR-COM-06, NFR-REL-02, NFR-REL-04, NFR-REL-06, TD-001, TD-003, TD-005)

## 4. Review evidence

- [x] 4.1 Write `review.md` in `openspec/changes/add-message-broker/` recording fresh command evidence, exit codes, and PASS verdicts for every proposal, spec, and design claim, including AI usage records (Refs: NFR-TST-09)

## Workflow follow-up

- Planning artifacts reviewed and approved by a teammate who is not the author, then merged to `main`.
- Implementation PR opened with green CI and team approval.
- Archive change using `/openspec-archive-change` as the final commit of the implementation PR.
