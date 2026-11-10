# Design: Platform Foundation

## Context

The repository currently provides requirements and architecture guidance but no application source.
The foundation must establish four independently deployable application components while preserving
data ownership and the communication paths defined in `openspec/config.yaml`.

## Decisions

### TD-001: Use Flask for all three backend services

**Serves:** NFR-ARC-02, NFR-ARC-03, NFR-TST-01, NFR-DEP-01.

Use Flask with a shared, small internal conventions package for configuration, health/version
responses, correlation IDs, structured logging, and error mapping. Ticketing uses Flask as the
initial implementation because the existing architecture already specifies Flask for core and
notification, the team is familiar with it, and keeping HTTP conventions aligned reduces foundation
complexity. The ticketing framework decision must be confirmed by the team before implementation
approval and recorded in an ADR.

Alternatives rejected:

- A different ticketing framework: increases cross-service conventions and toolchain complexity
  before the domain boundary is proven.
- A single backend: violates the required distributed architecture.

### TD-002: Use PostgreSQL ownership per backend

**Serves:** NFR-ARC-04, NFR-REL-04, NFR-DEP-03.

Run three PostgreSQL databases in development: `core_db`, `ticketing_db`, and `notification_db`.
Each service receives only its own connection string. Foundation migrations create only service
metadata, outbox/consumer inbox state where needed, and the ticketing trip read-model boundary.
Migrations are additive and compatible with the previous release.

Alternatives rejected:

- One shared database: permits accidental cross-component coupling and violates data ownership.
- A database per feature: adds operational cost without improving the component boundary.

### TD-003: Use RabbitMQ with a durable event envelope

**Serves:** NFR-COM-02, NFR-COM-03, NFR-COM-06, NFR-REL-02.

Core publishes versioned events through an outbox to a durable RabbitMQ exchange. Ticketing and
notification use separate durable queues and persist processed event identities in their own
databases. The envelope contains event ID, event type, schema version, occurred-at UTC timestamp,
correlation ID, and payload. Consumers acknowledge only after durable processing or durable duplicate
recognition.

Alternatives rejected:

- Direct core-to-service REST callbacks: couples core availability to supporting services and
  cannot provide the required durable event handoff.
- An in-process task queue: cannot support independently deployable consumers.

### TD-004: Use REST for immediate reads and bounded ticketing backfill

**Serves:** NFR-COM-01, NFR-COM-05, NFR-COM-07.

The web calls backend REST APIs. Ticketing may call core only to backfill a missing trip read-model
record, with a per-attempt timeout, bounded exponential backoff, correlation propagation, and a
dependency-unavailable result. Core never calls ticketing or notification. No foundation operation
uses a distributed transaction; cross-component consistency is achieved through the outbox,
idempotent consumers, and eventual read-model convergence.

Alternatives rejected:

- Shared reads from core tables: violates ownership.
- Distributed transactions: add unavailable coupling and are unnecessary for event-fed read models.

### TD-005: Containerize local development with explicit readiness

**Serves:** NFR-DEP-01, NFR-DEP-03, NFR-OBS-04, NFR-REL-04.

Provide one Dockerfile per application component and a compose topology containing web, core,
ticketing, notification, three PostgreSQL services, and RabbitMQ. Use named volumes for local
database/broker data, a private application network, health checks, and `.env.example`.
Production deployment configuration remains out of scope; the compose topology is a reproducible
development and integration-test environment.

Alternatives rejected:

- Host-installed dependencies: make fresh-checkout verification non-reproducible.
- One combined application image: prevents independent build and deployment.

## Data lifecycle

- Service metadata and outbox/inbox records are retained for operational replay and deduplication;
  retention and cleanup policy is documented before production deployment.
- The ticketing trip read model is rebuildable from core events and backfill; it is not the source
  of truth for core-owned schedule data.
- Development volumes persist across restarts and are disposable by an explicit operator command.
- No production backup policy is introduced by this foundation change.

## Contracts

Create these versioned files before implementation:

- `contracts/openapi/core-v1.yaml`
- `contracts/openapi/ticketing-v1.yaml`
- `contracts/openapi/notification-v1.yaml`
- `contracts/openapi/web-backend-v1.yaml`
- `contracts/events/core-event-v1.schema.json`

The contracts cover health/version responses, correlation metadata, error envelopes, the event
envelope, and the ticketing trip backfill boundary. Feature endpoints are added by later changes.

## Recovery and rollback

Rollback is a versioned image and migration rollback to the previous compatible release. Additive
migrations remain backward-compatible; destructive changes are not part of this foundation.
If event publishing fails, the outbox remains pending for retry. If a consumer fails, the durable
queue retains the message and the inbox prevents duplicate effects after recovery.

## Open questions requiring team confirmation

- Confirm the ticketing Flask decision and assign an owner for each component before implementation
  approval; record the result in a project ADR.
- Confirm the notification data handoff model for future indirect subscription matching; this
  foundation carries only the event/read-model boundary and does not implement matching.
- Select CI/CD, observability platform, deployment strategy, backup mechanism, payment step, and
  notification channels in separate approved changes.
