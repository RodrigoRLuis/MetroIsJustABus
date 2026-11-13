# Tasks

## 1. Contracts and architecture record

- [x] 1.1 Add `contracts/events/envelope.schema.json` and the initial versioned Core event schemas for trip and disruption changes, using the required envelope, `snake_case` fields and backward-compatibility rules; verify the schemas pass contract validation fixtures for valid and invalid envelopes (Refs: NFR-COM-03, NFR-COM-04, TD-002)
- [x] 1.2 Write `docs/adr/001-rabbitmq-event-messaging.md` recording RabbitMQ, the versioned topic exchange, per-consumer queues, routing keys and rejected topology alternatives; verify the ADR names the approved communication path and affected requirements (Refs: NFR-COM-02, NFR-COM-04, TD-001)

## 2. Broker deployment

- [x] 2.1 Add the RabbitMQ container configuration with a durable `core.events.v1` topic exchange, durable Ticketing and Notification queues, bindings, consumer-specific dead-letter queues and bounded retry policy; verify a clean deployment declares the expected topology without manual setup (Refs: NFR-COM-02, NFR-DEP-01, NFR-DEP-03, TD-001, TD-003)
- [x] 2.2 Add environment configuration and persistent storage for the broker, including non-secret defaults in `.env.example`, a named volume, internal network exposure and readiness validation of the declared topology; verify the readiness check fails before RabbitMQ is usable and passes after the topology is ready (Refs: NFR-AVL-04, NFR-OBS-04, NFR-REL-02, NFR-DEP-03, TD-004)
- [x] 2.3 Add broker operational documentation covering connection settings, queue ownership, retry/dead-letter retention, credential handling and rollback; verify every documented development command matches the deployment configuration (Refs: NFR-COM-04, NFR-DEP-03, NFR-OBS-04, TD-003, TD-004)

## 3. Messaging verification

- [x] 3.1 Add contract and integration tests using a real RabbitMQ container that publish one valid event and verify delivery to both consumer queues without direct Core-to-consumer calls; verify the test names include the mapped NFR IDs and passes with a clean environment (Refs: NFR-COM-02, NFR-COM-03, NFR-COM-04, TD-001, TD-002)
- [x] 3.2 Add failure tests for invalid schema rejection, publisher confirmation timeout, consumer redelivery, duplicate `event_id`, stale `occurred_at`, dead-letter exhaustion and broker restart with pending messages; verify each scenario produces the specified observable outcome and no event is silently lost (Refs: NFR-COM-05, NFR-COM-06, NFR-REL-01, NFR-REL-02, NFR-REL-06, TD-003, TD-004)
- [x] 3.3 Add a topology smoke test that confirms queue isolation: a failure or blocked acknowledgement on one consumer path does not prevent delivery to the other path; verify the test passes with each consumer failure simulated independently (Refs: NFR-AVL-02, NFR-COM-06, TD-001, TD-003)

## 4. Review evidence

- [x] 4.1 Write `review.md` in this change folder with a PASS or FAIL verdict for every proposal, spec, design and task claim, including the exact validation command, exit code, AI usage record, human interventions, failures and rework; verify all claims have fresh command evidence before archive (Refs: NFR-TST-09)

## Workflow follow-up

- A reviewer who is not the author approves the planning artifacts and merges them to `main` before implementation begins.
- Obtain approval from the owners of Core, Ticketing and Notification because their event contracts are affected.
- Run `openspec validate add-message-broker --strict` after all tracked tasks are complete.
- Apply the change only after the planning commit is present on `main`.
- Archive the change only after implementation review, `review.md` PASS verdicts and contract/deployment documentation checks are complete.
