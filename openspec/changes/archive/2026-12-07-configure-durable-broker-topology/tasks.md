# Tasks

## 1. Runtime topology and queue compatibility

- [x] 1.1 Make Core's runtime declarations bind only the event types assigned in `contracts/events/` and remove stale `#` bindings idempotently. Verify with `test_nfr_com_02_core_routes_events_to_assigned_queues` and `test_nfr_com_02_stale_catchall_binding_is_removed`. (Refs: NFR-COM-02, NFR-COM-03, NFR-COM-04; TD-001, TD-002)
- [x] 1.2 Preflight existing topology queues through the Management API; fail startup with migration guidance on incompatible declaration arguments without deleting queues/messages. Declare isolated durable primary, retry, and DLQ destinations and apply per-consumer policies without changing primary-queue arguments. Verify with `test_nfr_dep_03_incompatible_legacy_queue_fails_without_data_loss` and real-broker `test_nfr_rel_02_rejected_delivery_reaches_consumer_dlq`. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-003)
- [x] 1.3 Align Compose and `.env.example` with `RABBITMQ_PASSWORD` and `RABBITMQ_MANAGEMENT_URL`; remove the definitions-import and user-bootstrap path while retaining `rabbitmq-data`. Verify both Compose configurations and `test_nfr_dep_03_runtime_topology_configuration`. (Refs: NFR-REL-02, NFR-DEP-03; TD-001, TD-004)

## 2. CI integration and recovery tests

- [x] 2.1 Mark real-broker routing and DLQ tests as `integration`, use the existing `rabbitmq_url` fixture, and configure the CI broker with the Management plugin. Verify CI runs these tests without an environment-based skip and fails if `TEST_RABBITMQ_URL` is missing under `CI=true`. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-005)
- [x] 2.2 Keep only `test_nfr_rel_02_persistent_event_survives_broker_restart` behind explicit `RABBITMQ_TEST_COMPOSE_PROJECT` opt-in. Verify the event and topology survive a real broker restart with the named volume retained. (Refs: NFR-REL-02, NFR-DEP-03; TD-004, TD-005)

## 3. Operations documentation

- [x] 3.1 Update `docs/broker-topology.md` for runtime ownership, per-event bindings, internal DLX policies, inspection/cleanup, the #65 retry-policy boundary, and safe manual migration of legacy queues. Run every documented inspection command against the test broker. (Refs: NFR-REL-02, NFR-DEP-03; TD-003, TD-004)

## 4. Integration review

- [x] 4.1 Run the CI-equivalent integration command, Ruff, both Compose validations, and `openspec validate configure-durable-broker-topology --strict` plus `openspec validate --all --strict`; verify all routing, rejection, and restart scenarios. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-001, TD-005)
- [x] 4.2 Write `review.md` with fresh commands/results; mark the actual rejection-to-DLQ test PASS only after it passes, and record automatic retry/backoff as DEFERRED with #65 as follow-up. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-003, TD-005)

## Workflow follow-up

- The delta is synchronized with `openspec/specs/platform-foundation/spec.md`; keep them aligned if requirements change.
- Archive the change as the final commit of the implementation PR with `--skip-specs`, because its delta is already synchronized.
