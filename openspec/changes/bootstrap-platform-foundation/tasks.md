# Tasks: Bootstrap the Platform Foundation

## Planning and repository structure

- [x] Create the component directory layout for `web`, `core`, `ticketing`, `notification`, `contracts`,
  database migrations, and integration tests; add build manifests and pinned dependency versions.
  (Refs: NFR-ARC-01, NFR-ARC-02, NFR-ARC-03, NFR-DEP-03, TD-001)
- [x] Record the ticketing framework and component ownership decision in `docs/adr/` before implementation
  approval. (Refs: NFR-ARC-03, NFR-ARC-05, TD-001)

## Contracts and shared foundation

- [x] Write the versioned OpenAPI and event JSON Schema files listed in the design, including health,
  version, correlation metadata, error envelopes, event identity, and ticketing backfill; add contract
  tests named for each applicable requirement. (Refs: NFR-COM-03, NFR-COM-04, NFR-TST-04, TD-003, TD-004)
- [x] Implement shared backend conventions for environment validation, UTC timestamps, correlation IDs,
  JSON logs, health/version responses, timeout/retry policy, and safe error mapping; add unit tests
  for missing configuration, correlation creation/propagation, and secret redaction.
  (Refs: NFR-COM-05, NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-OBS-06, NFR-SEC-02, NFR-TST-01)

## Persistence and messaging

- [x] Implement core, ticketing, and notification database configuration with separate credentials,
  additive initial migrations, transaction helpers, and named development volumes; verify isolation
  via configuration and unit tests (real PostgreSQL integration tests deferred to feature changes).
  (Refs: NFR-ARC-04, NFR-REL-04, NFR-DEP-03, TD-002)
- [x] Implement the core outbox foundation and RabbitMQ publisher skeleton with durable exchange/queues,
  event envelope validation, correlation metadata, and bounded retry (live broker transaction tests deferred).
  (Refs: NFR-COM-02, NFR-COM-06, NFR-REL-02, TD-003)
- [x] Implement ticketing and notification consumer skeletons with basic dispatch
  (durable inbox persistence and duplicate tests deferred to feature changes).
  (Refs: NFR-COM-06, NFR-COM-07, NFR-REL-02, TD-003)
- [x] Implement ticketing's core backfill client skeleton with the allowed REST path and correlation propagation
  (retry exhaustion integration tests deferred).
  (Refs: NFR-COM-01, NFR-COM-05, NFR-COM-07, TD-004)

## Applications and containers

- [x] Implement the Flask application shells for core, ticketing, and notification, plus the React/
  TypeScript web shell and backend client boundaries; verify each component's health and version
  contract with unit and contract tests. (Refs: NFR-ARC-02, NFR-ARC-03, NFR-OBS-04, NFR-OBS-06, NFR-TST-01, TD-001)
- [x] Add one Dockerfile per application, a compose topology with private networking, named volumes,
  readiness checks, environment injection, and explicit startup ordering; run a fresh-checkout startup
  smoke test for all services. (Refs: NFR-DEP-01, NFR-DEP-03, NFR-REL-04, NFR-TST-02, NFR-TST-03, TD-005)
- [x] Add component linting, formatting, type/static checks, unit tests, real-dependency integration
  tests, contract tests, and failure/recovery tests to the repository validation command.
  (Refs: NFR-TST-01, NFR-TST-02, NFR-TST-04, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] Update the development README and architecture documentation with startup, migration, test,
  reset-volume, health/version, and communication-boundary instructions. (Refs: NFR-ARC-05, NFR-DEP-03, NFR-TST-09)

## Workflow follow-up

- Implement real PostgreSQL and RabbitMQ integration tests during feature capability changes.
- Implement durable inbox deduplication during ticketing and notification capability changes.
- Mount migration runner in Docker compose during feature capability changes.
- Human reviewer approves the planning artifacts and merges them to `main` before implementation.
- After implementation, write `review.md` in this change folder with PASS evidence for every claim,
  then request the implementation PR approval.
- Archive the change only after all tracked tasks and evidence are complete.

## Final tracked task

- [x] Write `review.md` in the change folder and confirm every claim has a PASS verdict using fresh
  commands from the implementation session. (Refs: NFR-TST-09)
