# Proposal: Bootstrap the Platform Foundation

## What Changes

Create the first runnable implementation foundation for MetroIsJustABus:

- a React/TypeScript web application;
- independently buildable Flask services for core, ticketing, and notification;
- one PostgreSQL database owned by core and one owned by ticketing;
- a notification PostgreSQL database;
- RabbitMQ for core events consumed by ticketing and notification;
- versioned HTTP and event contracts;
- local container orchestration, persistent development data, migrations, configuration templates,
  health/version endpoints, and baseline unit/integration/contract tests.

The foundation will establish service boundaries and safe communication paths without implementing
the full passenger or staff feature set.

## Why

The repository currently contains requirements and architecture guidance but no application source,
database schemas, service contracts, or containerized runtime. A consistent foundation is needed
before feature work can be implemented and verified independently across the web, core, ticketing,
and notification components.

The change directly establishes the distributed architecture required by:

Requirements: NFR-ARC-01 (Must), NFR-ARC-02 (Must), NFR-ARC-03 (Must), NFR-ARC-04 (Must), NFR-ARC-05 (Must), NFR-COM-01 (Must), NFR-COM-02 (Must), NFR-COM-03 (Must), NFR-COM-04 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-COM-07 (Must), NFR-AVL-01 (Must), NFR-AVL-02 (Must), NFR-REL-02 (Must), NFR-REL-04 (Must), NFR-OBS-04 (Must), NFR-OBS-06 (Must), NFR-TST-01 (Must), NFR-TST-02 (Must), NFR-TST-04 (Must), NFR-TST-05 (Must), NFR-DEP-01 (Must), NFR-DEP-03 (Must).

## Scope

### In scope

- Repository layout and build manifests for all four application components.
- Three owned PostgreSQL databases: core, ticketing, and notification.
- RabbitMQ exchange, queues, durable delivery, and local persistence.
- Core outbox foundation and event envelope.
- Versioned OpenAPI and JSON Schema contract skeletons in `contracts/`.
- Environment configuration, `.env.example`, service health/version endpoints,
  structured logging, and correlation ID propagation.
- Dockerfiles and a development compose topology with readiness checks.
- Initial migrations, database ownership boundaries, and migration compatibility rules.
- Baseline unit, real-dependency integration, contract, and startup smoke tests.

### Out of scope

- Passenger or staff feature workflows beyond the service scaffolding required to run them.
- Payment-provider integration and notification channel selection.
- Production hosting, CI/CD platform selection, observability platform selection,
  backup infrastructure, and deployment strategy.
- Fleet management, route optimization, multimodal navigation, and deferred product features.

## Impact

- **web:** new React/TypeScript application shell and REST client boundaries.
- **core:** Flask service, core database, migrations, outbox, event publisher, and contracts.
- **ticketing:** Flask service, ticketing database, migrations, event-consumer skeleton,
  and the local trip read model boundary.
- **notification:** Flask API and worker, notification database, migrations, and event-consumer skeleton.
- **contracts/:** versioned OpenAPI documents and JSON Schemas for health/version and the initial
  core event envelope.
- **Infrastructure:** Dockerfiles, compose configuration, health checks, persistent volumes,
  network isolation, and environment templates.
- **Tests:** unit tests per component, real-container integration tests, contract tests,
  and compose startup/health smoke tests.
- **Documentation:** development run instructions, architecture boundary notes, and ADRs for
  technology and foundation decisions.

## Risks and mitigations

- **Incomplete domain schemas:** keep migrations limited to foundation tables and add feature data
  in later capability changes.
- **Service coupling:** enforce the allowed communication paths and contract tests before feature code.
- **Lost events:** write the outbox row in the same transaction as the core state change and make
  publishing/consumption idempotent.
- **Environment drift:** commit Dockerfiles, compose configuration, migration versions, and
  `.env.example`; keep secrets out of the repository.
