# Tasks

## 1. Version Policy and Compatibility Gate

- [x] 1.1 Update `contracts/README.md` to document compatible optional additions, the specified breaking changes, versioned schema filenames, and retention of prior schemas; verify the documentation agrees with the event-versioning scenarios in the spec (Refs: NFR-COM-08, NFR-TST-04, TD-002)
- [x] 1.2 Implement comparison of effective event schemas and referenced payload schemas against a supplied base revision; add tests for optional additions, removals/renames, required additions, type or enum changes, tightened constraints, unknown keyword changes, and a valid new version that composes with the shared envelope. Verify with `python -m pytest tests/test_contracts.py -k event_schema_compatibility` (Refs: NFR-COM-08, NFR-TST-04, TD-002)
- [x] 1.3 Wire the pull request base revision into the CI compatibility check and ensure missing base history fails visibly. Verify with `python -m pytest tests/test_contracts.py -k compatibility_gate` and the CI workflow check (Refs: NFR-COM-08, NFR-TST-04, TD-002)

## 2. Runtime Event Validation

- [x] 2.1 Allow positive integer `event_version` values in the shared `core-event-v1` envelope schema while pinning exact versions in event-type schemas; add a shared, cached JSON Schema validator for envelope and event-type/version contracts, with explicit errors for invalid, unknown, or unavailable schemas. Test every catalogued example, a valid v2 event schema, invalid envelope and payload, unknown event type, unsupported version, and format failure with `python -m pytest tests/test_messaging.py -k event_schema_validator` (Refs: NFR-COM-03, NFR-TST-04, TD-001)
- [x] 2.2 Enforce validation before Core outbox persistence and event serialization/publication; verify all catalogued event examples pass and invalid events are neither stored nor published with `python -m pytest tests/test_messaging.py -k core_event_contract` (Refs: NFR-COM-03, NFR-TST-04, TD-001)
- [x] 2.3 Validate Ticketing and Notification events before processing, enforce each consumer's contract assignment, and add tests for every subscribed event plus invalid and unassigned events. Verify with `python -m pytest tests/test_messaging.py -k consumer_event_contract` (Refs: NFR-COM-03, NFR-TST-04, TD-001)

## 3. Runtime Images and Integration

- [x] 3.1 Include the canonical `contracts/` tree and pinned JSON Schema/date-time validation dependencies in Core, Ticketing and Notification images; add an image smoke test that resolves and validates a real event schema in each image. Verify with `docker compose --env-file .env.example build core ticketing notification` and the image smoke test (Refs: NFR-COM-03, NFR-TST-04, TD-003)
- [x] 3.2 Run the full backend unit, contract and real-dependency integration suite and verify the compose configuration and backend image builds succeed with validation enabled. Verify with `python -m pytest`, `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`, `docker compose --env-file .env.example config`, and the backend image build command (Refs: NFR-COM-03, NFR-COM-08, NFR-TST-04, TD-001)
- [x] 3.3 Write `review.md` in this change directory with each claim marked PASS or DEFERRED, the exact command and exit code, and a reason and follow-up for every deferred claim; verify that every claim has the required evidence fields (Refs: NFR-COM-03, NFR-COM-08, NFR-TST-04)

## Workflow follow-up

- Obtain approval from the owners of Core, Ticketing and Notification before merging the interface change.
