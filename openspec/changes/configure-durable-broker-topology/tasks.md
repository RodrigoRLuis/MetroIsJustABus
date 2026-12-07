# Tasks

## 1. Runtime topology and queue compatibility

- [x] 1.1 Make Core's runtime declarations bind only the event types assigned in `contracts/events/` and remove stale `#` bindings idempotently. Verify with `test_nfr_com_02_core_routes_events_to_assigned_queues` and `test_nfr_com_02_stale_catchall_binding_is_removed`; both are covered by the successful Backend Quality & Tests job in PR run #47908408156. (Refs: NFR-COM-02, NFR-COM-03, NFR-COM-04; TD-001, TD-002)
- [x] 1.2 Declare isolated durable primary, retry, and DLQ destinations and apply per-consumer Management API policies without changing primary-queue declaration arguments. Verify with real-broker `test_nfr_rel_02_rejected_delivery_reaches_consumer_dlq`, which rejects a delivered message with `requeue=False` and checks the correct DLQ and unaffected consumer; the test and CI job passed in PR run #47908408156. (Refs: NFR-COM-02, NFR-REL-02; TD-003)
- [x] 1.3 Add unit failure tests for Management API unavailability and bounded retries. Stub `urlopen`, inject the sleep function, and verify `test_nfr_rel_02_management_api_unavailable_prevents_publish` proves topology initialization fails and no event is published without real sleeps or clocks. (Refs: NFR-REL-02, NFR-COM-04; TD-003)
- [ ] 1.4 Require `RABBITMQ_DEFAULT_USER` in Compose, align both Compose configurations and `.env.example`, and verify configuration fails when the required value is absent. Before merge, have the authorized VM operator add `RABBITMQ_DEFAULT_USER` and `RABBITMQ_MANAGEMENT_URL` to `/opt/metroisjustabus/.env`; record confirmation without exposing values. (Refs: NFR-REL-02, NFR-DEP-03; TD-001, TD-004)

## 2. CI integration and recovery tests

- [x] 2.1 Mark real-broker routing and DLQ tests as `integration`, use the existing `rabbitmq_url` fixture, and configure the CI broker with the Management plugin. Verify the Backend Quality & Tests and OpenSpec Governance Validation jobs pass in PR run #47908408156 with the broker URL configured and no test skip. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-005)
- [x] 2.2 Keep only `test_nfr_rel_02_persistent_event_survives_broker_restart` behind explicit `RABBITMQ_TEST_COMPOSE_PROJECT` opt-in. Verify the event and topology survive a real broker restart with the named volume retained. (Refs: NFR-REL-02, NFR-DEP-03; TD-004, TD-005)

## 3. Operations documentation

- [x] 3.1 Update `docs/broker-topology.md` for runtime ownership, per-event bindings, internal DLX policies, Management API failure behavior, production environment requirements, inspection/cleanup, and the #65 retry-policy boundary. Run every documented inspection command against the test broker. (Refs: NFR-REL-02, NFR-DEP-03; TD-003, TD-004)

## 4. Integration review

- [x] 4.1 Run the CI-equivalent integration command, Ruff, both Compose validations, and `openspec validate configure-durable-broker-topology --strict` plus `openspec validate --all --strict`; verify all routing, rejection, and restart scenarios. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-001, TD-005)
- [x] 4.2 Write `review.md` with fresh commands/results and PASS or DEFERRED for every claim; include the rejection-to-DLQ and Management API failure tests, cite PR run #47908408156, remove local machine paths, and record automatic retry/backoff as DEFERRED with #65 as follow-up. (Refs: NFR-COM-02, NFR-REL-02, NFR-DEP-03; TD-003, TD-005)

## Workflow follow-up

- Restore `openspec/specs/platform-foundation/spec.md` to `origin/main` before archiving the revised delta as the final commit of the implementation PR.
