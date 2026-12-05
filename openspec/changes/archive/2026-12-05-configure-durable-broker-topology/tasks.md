# Tasks

## 1. Declarative topology and publisher alignment

- [x] 1.1 Add RabbitMQ definitions and configuration for the existing versioned exchange, independent durable consumer queues, and consumer-specific retry/dead-letter destinations; mount them read-only in `docker-compose.yml` and retain `rabbitmq-data`. Verify with `docker compose --env-file .env.example config`, `test_nfr_dep_03_broker_definitions_match_current_publisher`, and `test_nfr_dep_03_retry_delay_is_not_fixed_in_broker_definitions`. (Refs: NFR-DEP-03, NFR-REL-02; TD-001)
- [x] 1.2 Align `core/messaging.py` with the declarative topology and remove runtime declarations of consumer-owned queues. Verify with `test_nfr_com_02_publisher_uses_versioned_exchange_without_declaring_consumer_queues` and the broker-definition consistency test. (Refs: NFR-COM-02, NFR-COM-03; TD-002)

## 2. Real-broker verification and operations documentation

- [x] 2.1 Add RabbitMQ integration tests for independent fan-out, a slow or unavailable consumer, and consumer-specific terminal dead-letter routing. Verify with `test_nfr_com_02_core_event_fans_out_to_independent_queues`, `test_nfr_com_02_slow_consumer_does_not_block_other_queue`, and `test_nfr_rel_02_terminal_failure_uses_consumer_dead_letter_queue` against a real broker. (Refs: NFR-COM-02, NFR-REL-02; TD-003, TD-005)
- [x] 2.2 Add the broker restart persistence test and document topology inspection and explicit dead-letter queue cleanup in `docs/broker-topology.md`. Verify with `test_nfr_rel_02_persistent_event_survives_broker_restart` and by running the documented `rabbitmqctl` inspection commands against the compose broker. (Refs: NFR-REL-02, NFR-DEP-03; TD-004, TD-005)

## 3. Integration review

- [x] 3.1 Run the documented broker integration command, the relevant repository checks, and `openspec validate configure-durable-broker-topology --strict`; verify all topology scenarios pass with a real RabbitMQ container and the compose configuration remains valid. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-001, TD-005)
- [x] 3.2 Write `review.md` in this change folder, recording each claim, exact command, exit code, and PASS or DEFERRED verdict with a reason and follow-up for every deferred claim; verify it reflects fresh implementation evidence and does not claim delivery-semantics work from outside this change. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-003, TD-005)
