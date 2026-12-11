# platform-foundation Specification

## Purpose
Establishes the initial runnable architecture, shared component layout, containers, persistence, and communication foundation.

## Requirements

### Requirement: Independently runnable components

The system SHALL provide independently buildable and runnable web, core, ticketing, and notification
components, each with its own source manifest, configuration, container image, and `GET /health` and
`GET /version` endpoints.

Implements: NFR-ARC-01, NFR-ARC-02, NFR-ARC-03, NFR-OBS-04, NFR-OBS-06, NFR-DEP-01

#### Scenario: All components start locally

- **WHEN** the development compose topology is started with the documented environment
- **THEN** all four application containers become ready and each health endpoint reports readiness
- **AND** each version endpoint reports the application version and source commit.

#### Scenario: One component is unavailable

- **WHEN** notification is stopped after the other components are healthy
- **THEN** core, ticketing, and web health endpoints remain independently reachable
- **AND** the compose topology reports notification as unavailable without masking unrelated services.

### Requirement: Owned persistence

Each backend component SHALL use only its own PostgreSQL database, with versioned migrations that are applied
automatically before the component starts and recorded so that each runs exactly once, durable development
storage, transaction support, separate migration and application database users, and no cross-component
database access.

Implements: NFR-ARC-04, NFR-REL-04, NFR-DEP-03, NFR-DEP-08

#### Scenario: Databases are isolated

- **WHEN** the local topology is inspected and each service runs its migration step
- **THEN** core, ticketing, and notification connect to distinct database names and credentials
- **AND** no service is configured with another service's database URL.

#### Scenario: Database container restarts

- **WHEN** a database container is restarted without deleting its named volume
- **THEN** its migrated foundation data remains available after readiness is restored.

#### Scenario: Migrations apply to an empty database

- **WHEN** the topology starts against empty database volumes
- **THEN** each backend's migration step applies all of that backend's migrations before the backend starts
- **AND** each backend then becomes ready.

#### Scenario: Applied migrations are not reapplied

- **GIVEN** a database on which every migration has already been applied
- **WHEN** the migration step runs again
- **THEN** no migration is applied a second time
- **AND** the schema and the stored data are unchanged.

#### Scenario: Failed migration stops the start

- **WHEN** a migration fails while the migration step runs
- **THEN** the migration step exits with a non-zero status and leaves no partial result of that migration
- **AND** the backend that depends on it does not start.

#### Scenario: Concurrent migration runs

- **WHEN** two migration steps run against the same database at the same time
- **THEN** each migration is applied exactly once
- **AND** both steps finish without error.

#### Scenario: Application user cannot change the schema

- **WHEN** a backend connected with its application database user tries to create, alter or drop a table
- **THEN** the database rejects the statement
- **AND** reading and writing rows in that backend's own tables succeeds with the same user.

### Requirement: Versioned contracts and allowed communication

Core SHALL publish versioned machine-readable HTTP, event and access-token contracts. Communication SHALL use
only web-to-backend REST, Ticketing-to-Core REST for backfill, and Core events to Ticketing and Notification.
RabbitMQ SHALL route events through a durable versioned topic exchange to independent durable queues with
consumer-specific retry and dead-letter destinations.

Implements: NFR-ARC-04, NFR-ARC-05, NFR-COM-01, NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Approved communication paths

- **WHEN** foundation components exchange requests or events
- **THEN** web uses REST to backend services, Ticketing calls Core over REST only for backfill, and Core publishes events to RabbitMQ for Ticketing and Notification
- **AND** no other component-to-component communication path is used.

#### Scenario: Contract artifacts are available

- **WHEN** a developer checks `contracts/`
- **THEN** `contracts/openapi/core-v1.yaml` describes every core endpoint with its parameters, request body,
  response schemas and error responses
- **AND** each core event type has a JSON Schema for its `data`, used inside the shared event envelope
- **AND** the access-token claims have a JSON Schema
- **AND** contract tests validate every contract document and every example it contains.

#### Scenario: Contract example violates its schema

- **WHEN** an example in a contract document does not validate against the schema it illustrates
- **THEN** the contract tests fail and name the document and the example.

#### Scenario: Implemented endpoints match their contract

- **WHEN** contract tests call the implemented core endpoints
- **THEN** every response body validates against the response schema declared for it in `core-v1.yaml`.

#### Scenario: Trip events and trip endpoints share one schema

- **WHEN** a developer reads the data schema of any `core.trip.*` event type
- **THEN** it is the Trip snapshot schema returned by the trip endpoints, plus an optional `cause_disruption_id`.

#### Scenario: Errors use the shared error shape

- **WHEN** any core endpoint in the contract declares an error response
- **THEN** its body is the shared error schema with `error.code`, `error.message` and `error.correlation_id`.

#### Scenario: Forbidden direct call

- **WHEN** notification needs core-owned information during foundation operation
- **THEN** notification does not call core
- **AND** the design records the event-owned data boundary for later notification capabilities.

### Requirement: Event contracts are validated at producer and consumer boundaries

Core SHALL validate each event against the shared envelope and the schema for its event type and version before publication. Ticketing and Notification SHALL validate subscribed events before processing them, and SHALL reject invalid or unsupported events explicitly without invoking the event processor.

Implements: NFR-COM-03, NFR-TST-04

#### Scenario: Core rejects an invalid event

- **WHEN** Core attempts to publish an event whose envelope or payload does not match its versioned schema
- **THEN** publication fails with an explicit contract validation error
- **AND** the broker receives no event.

#### Scenario: Consumer rejects an invalid or unsupported event

- **WHEN** Ticketing or Notification receives an event with an invalid envelope, invalid payload, or unsupported version
- **THEN** it raises an explicit contract validation error
- **AND** it does not invoke event processing.

### Requirement: Shared event envelope supports versioned contracts

The `core-event-v1` envelope schema SHALL accept positive integer `event_version` values. Each event-type/version schema SHALL constrain `event_version` to its exact supported version.

Implements: NFR-COM-03, NFR-COM-08

#### Scenario: A v2 event uses the shared envelope

- **GIVEN** an event-type schema pins `event_version` to 2
- **WHEN** the event is validated against the shared envelope and that event-type schema
- **THEN** the shared envelope accepts the positive version
- **AND** the event-type schema enforces version 2.

### Requirement: Event schema versions preserve compatibility

Optional event fields SHALL be added without changing `event_version`. An incompatible change SHALL use a new `event_version` and schema file while retaining the previous version; compatibility checks SHALL compare changed schemas with the pull request base revision and reject breaking changes under an unchanged version.

Implements: NFR-COM-08, NFR-TST-04

#### Scenario: Optional field is added

- **GIVEN** an event schema in the pull request base revision
- **WHEN** the current schema adds an optional field without changing `event_version`
- **THEN** events valid under the base schema remain valid under the current schema.

#### Scenario: Breaking change keeps the old version

- **GIVEN** an event schema in the pull request base revision
- **WHEN** a same-version schema change removes or renames a field, adds a required field, changes a type or enum, or tightens a constraint
- **THEN** the compatibility check fails and requires a new event version.

#### Scenario: Breaking change adds a new version

- **WHEN** an incompatible event change is introduced under a new `event_version`
- **THEN** a matching versioned schema is added
- **AND** that schema composes with the shared envelope while constraining its exact version
- **AND** the previous versioned schema remains available for existing consumers.

### Requirement: Event contract tests cover producers and assigned consumers

Automated contract tests SHALL verify schema-valid Core producer events and schema-valid handling by every consumer assigned to each catalogued event type.

Implements: NFR-TST-04

#### Scenario: Catalogued events match producer and consumer contracts

- **WHEN** contract tests exercise every catalogued event type through the Core producer boundary and its assigned consumers
- **THEN** each event conforms to the same versioned schema at each boundary
- **AND** each consumer processes only event types assigned to it.

#### Scenario: Event type is not assigned to a consumer

- **WHEN** a consumer receives a catalogued event type not assigned to it
- **THEN** the event is rejected before processing.

### Requirement: Resilient remote communication

Every foundation remote call SHALL have a timeout, bounded retries with backoff where safe,
correlation ID propagation, and an explicit dependency-down outcome; effectful operations SHALL
support idempotency keys and duplicate handling.

Implements: NFR-COM-05, NFR-COM-06, NFR-COM-07, NFR-REL-02

#### Scenario: Core is unavailable during ticketing backfill

- **WHEN** ticketing requests a missing trip from core and core times out
- **THEN** ticketing stops after the configured bounded retry policy
- **AND** returns a defined dependency-unavailable result without creating partial data.

#### Scenario: Backfill reads the public trip endpoint

- **WHEN** ticketing backfills a trip it does not hold
- **THEN** it requests `GET /api/v1/trips/{trip_id}` from core with its `X-Correlation-Id`
- **AND** it reads the Trip snapshot returned by core according to the Trip schema.

#### Scenario: Trip unknown to core

- **WHEN** core answers a backfill request with `404` and code `TRIP_NOT_FOUND`
- **THEN** ticketing does not retry the request
- **AND** returns a trip-not-found result that is distinct from dependency-unavailable, without creating data.

#### Scenario: Duplicate event delivery

- **WHEN** ticketing or notification receives the same event more than once
- **THEN** the consumer records or applies it at most once using a durable event identity
- **AND** acknowledges the duplicate without creating duplicate domain effects.

#### Scenario: Committed core change

- **WHEN** core commits a state change that produces an event
- **THEN** the state change and outbox row commit atomically
- **AND** a publisher can retry delivery after broker or process failure without losing the event.

### Requirement: Foundation observability and configuration

Every component SHALL read runtime configuration from environment variables, emit structured JSON
logs with a correlation ID, and expose versioned health information without logging secrets,
tokens, passwords, or personal data.

Implements: NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-OBS-06, NFR-SEC-02

#### Scenario: Correlation ID propagation

- **WHEN** a request includes `X-Correlation-Id`
- **THEN** the receiving service includes the same ID in structured logs and downstream REST or event metadata
- **AND** creates an ID at the edge when the header is absent.

#### Scenario: Missing required configuration

- **WHEN** a service starts without a required non-secret configuration value
- **THEN** startup fails with an actionable configuration error
- **AND** the service does not silently use a production-like default.

### Requirement: Automated foundation verification

The repository SHALL provide automated unit, real-dependency integration, contract, and startup smoke
tests for the foundation and shall run static quality checks for every component.

Implements: NFR-TST-01, NFR-TST-02, NFR-TST-04, NFR-TST-05, NFR-TST-06, NFR-TST-09

#### Scenario: Fresh checkout verification

- **WHEN** the documented validation command is run from a fresh checkout with supported dependencies
- **THEN** all foundation tests and quality checks run without relying on host-installed databases or brokers
- **AND** failures identify the component and check that failed.

#### Scenario: Restart and retry verification

- **WHEN** an integration test stops a dependency, delivers a duplicate message, or repeats an idempotent request
- **THEN** the test verifies the documented recovery, bounded retry, or duplicate-safe outcome.

### Requirement: Trip read endpoints

Core SHALL serve `GET /api/v1/trips/{trip_id}` and `GET /api/v1/trips` without requiring authentication,
returning trips as snapshots that conform to the Trip schema. The list SHALL filter by `line_id`, a service-day
range, `updated_since` and `stop_id` (trips with a stop time at that stop), and SHALL return pages through an
opaque cursor in a stable order.

Implements: NFR-COM-01, NFR-COM-03, FR-HIS-02

#### Scenario: Trip found

- **GIVEN** a stored trip
- **WHEN** a client without an `Authorization` header requests `GET /api/v1/trips/{trip_id}`
- **THEN** core answers `200` with the Trip snapshot: `trip_id`, `line_id`, `schedule_id`, `service_day`,
  `status`, `capacity`, `updated_at` and `stops` ordered by `sequence`
- **AND** each stop has `sequence`, `stop_id`, `local_time`, `scheduled_at`, `expected_at`, `not_served` and
  `alternative_stop_id`.

#### Scenario: Trip not found

- **WHEN** a client requests a well-formed `trip_id` that core does not hold
- **THEN** core answers `404` with error code `TRIP_NOT_FOUND`.

#### Scenario: Malformed request

- **WHEN** a client sends a `trip_id` or `stop_id` that is not a UUID, a service day that is not a date, or a
  cursor that core did not issue
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Trips of a line and service-day range

- **WHEN** a client requests `GET /api/v1/trips` with `line_id`, `service_day_from` and `service_day_to`
- **THEN** core returns only trips of that line whose service day lies in that inclusive range.

#### Scenario: Trips at a stop over a service-day range

- **GIVEN** stop `Rato` is on line `3` and line `7`, and trips of both lines ran on `2026-12-07` and
  `2026-12-08`
- **WHEN** a client requests `GET /api/v1/trips` with `stop_id` `Rato`, `service_day_from` `2026-12-07` and
  `service_day_to` `2026-12-07`
- **THEN** core returns every trip of service day `2026-12-07` that has a stop time at `Rato`, of both lines and
  in any status, including trips that did not serve `Rato` because of a diversion
- **AND** no trip without a stop time at `Rato`.

#### Scenario: Stop filter on an unknown or deactivated stop

- **WHEN** a client requests `GET /api/v1/trips` with a well-formed `stop_id` that core does not hold, or of a
  deactivated stop
- **THEN** core answers `200` with the trips that have a stop time at it, which is none for an unknown stop.

#### Scenario: Catching up after a gap

- **WHEN** a client requests `GET /api/v1/trips` with `updated_since`
- **THEN** core returns only trips whose `updated_at` is later than that instant, ordered by `updated_at` and
  then `trip_id`
- **AND** following each returned cursor until none is returned yields every such trip exactly once.

#### Scenario: Trip updated while a client pages

- **WHEN** a trip that was already returned on an earlier page is updated while the client is still paging
- **THEN** the trip appears again on a later page with its newer `updated_at`
- **AND** no other trip is skipped.

#### Scenario: Trip running past midnight

- **GIVEN** a trip on service day `2026-10-24` with a stop at local time `24:35`
- **WHEN** a client requests that trip
- **THEN** the trip shows `service_day` `2026-10-24`
- **AND** the stop shows `local_time` `"24:35"` and `scheduled_at` `2026-10-24T23:35:00Z`.

#### Scenario: Trip on a daylight-saving change day

- **GIVEN** a trip on service day `2026-10-25` with stops at local times `00:50` and `01:30`, stored with their
  first occurrence in `Europe/Lisbon`
- **WHEN** a client requests that trip
- **THEN** the stops show `scheduled_at` `2026-10-24T23:50:00Z` and `2026-10-25T00:30:00Z`
- **AND** every instant in the response is in UTC and `scheduled_at` never decreases along the stops.

#### Scenario: Core database unavailable

- **WHEN** core cannot reach its database while serving a trip request
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE` within its request timeout.

### Requirement: Core schema enforces its consistency rules

Core's database SHALL reject, through constraints, every write that breaks a uniqueness or consistency rule of
the core data model that the database can express, independent of any check in the application.

Implements: NFR-ARC-04, NFR-DEP-08

#### Scenario: Duplicate trip for one template and service day

- **GIVEN** a trip generated from a template trip for service day `2026-12-07`
- **WHEN** a second trip for the same template trip and service day is inserted
- **THEN** the database rejects the insert.

#### Scenario: Overlapping schedules with equal priority

- **GIVEN** a published schedule of a line with priority 0 for Monday to Friday from `2026-12-01` to `2026-12-31`
- **WHEN** a second schedule of the same line with priority 0 that includes Friday and the dates `2026-12-20` to
  `2026-12-27` is published
- **THEN** the database rejects it
- **AND** the same schedule with priority 1, or with only Saturday and Sunday, is accepted.

#### Scenario: Concurrent publication of overlapping schedules

- **WHEN** two transactions publish overlapping schedules of the same line with equal priority at the same time
- **THEN** exactly one of them commits
- **AND** the other is rejected without leaving any of its rows.

#### Scenario: Invalid schedule window

- **WHEN** a schedule is stored with `valid_to` before `valid_from`, or with a window of more than 90 service days
- **THEN** the database rejects it.

#### Scenario: Stop time outside the service day

- **WHEN** a template or trip stop time is stored below `00:00` or above `47:59` of its service day
- **THEN** the database rejects it.

#### Scenario: Capacity not positive

- **WHEN** a template trip or trip is stored with a capacity of zero or less
- **THEN** the database rejects it.

#### Scenario: Duplicate account email

- **GIVEN** an account with email `ana@example.org`
- **WHEN** another account with email `Ana@Example.org` is stored
- **THEN** the database rejects it.

#### Scenario: Unknown account role

- **WHEN** an account is stored with a role other than `passenger` or `staff`
- **THEN** the database rejects it.

#### Scenario: Incomplete delay disruption

- **WHEN** a disruption of type `delay` is stored without `delay_minutes` or `delay_from_sequence`
- **THEN** the database rejects it.

#### Scenario: Duplicate disruption scope entry

- **WHEN** the same line, stop or trip is added twice to one disruption's scope
- **THEN** the database rejects the second entry.

### Requirement: Per-consumer event routing

The broker definitions SHALL bind each consumer queue only to its event types in `contracts/events/`: trip events to ticketing; disruption, stop, line and schedule events, trip events other than `core.trip.scheduled` and `core.account.deleted` to notification. Core SHALL publish events persistent, mandatory and confirmed, with `event_id` as message id and the `correlation_id`, without declaring topology.

Implements: NFR-COM-02, NFR-COM-03, NFR-COM-04, NFR-COM-06, NFR-OBS-03

#### Scenario: Scheduled trip goes to ticketing only

- **WHEN** core publishes `core.trip.scheduled`
- **THEN** it is delivered to `ticketing.core-events.v1`
- **AND** it is not delivered to `notification.core-events.v1`.

#### Scenario: Trip change goes to both consumers

- **WHEN** core publishes `core.trip.cancelled`
- **THEN** it is delivered to both `ticketing.core-events.v1` and `notification.core-events.v1`.

#### Scenario: Disruption goes to notification only

- **WHEN** core publishes `core.disruption.registered`
- **THEN** it is delivered to `notification.core-events.v1`
- **AND** it is not delivered to `ticketing.core-events.v1`.

#### Scenario: Consumer down while core publishes

- **GIVEN** the notification consumer is stopped
- **WHEN** core publishes `core.disruption.registered`
- **THEN** the event waits in the durable notification queue
- **AND** it is delivered once the consumer is running again.

#### Scenario: Catch-all binding left from an earlier release

- **GIVEN** a consumer queue from an earlier release that still has a stale catch-all `#` binding
- **WHEN** the stale `#` binding is removed and RabbitMQ loads its declarative definitions
- **THEN** the queue receives only its listed event types
- **AND** reloading the declarative definitions changes nothing.

#### Scenario: Unroutable event fails publish when mandatory is enabled

- **GIVEN** an event whose routing key has no bound queue on `core.events.v1`
- **WHEN** core publishes the event with `mandatory=True`
- **THEN** the broker returns the unroutable message and core fails the publish explicitly without silently dropping the event.

#### Scenario: Message carries the event identity

- **WHEN** core publishes an event with `event_id` E and `correlation_id` C
- **THEN** the delivered message is persistent, its message id is E and its correlation id is C.

### Requirement: Durable broker queues and dead-letter routing

RabbitMQ declarative broker definitions SHALL provide a durable topic exchange, consumer retry and dead-letter exchanges, separate durable primary, retry, and dead-letter queues for each consumer, and dead-letter policies. Rejected messages SHALL reach only the rejecting consumer's dead-letter queue. The topology and queued events SHALL survive broker restarts when the named volume is retained.

Implements: NFR-COM-02, NFR-COM-04, NFR-REL-02, NFR-DEP-03

#### Scenario: Core event reaches independent consumer queues

- **WHEN** Core publishes a persistent event using the versioned exchange and Core event routing-key convention
- **THEN** RabbitMQ routes a copy to each consumer's separate durable queue
- **AND** each queue is bound independently so one consumer's state does not consume or remove the other's copy.

#### Scenario: One consumer is slow or unavailable

- **WHEN** Ticketing or Notification is not consuming events
- **THEN** its event remains in its own durable queue
- **AND** the other consumer continues receiving its independently routed copy.

#### Scenario: Consumer-specific dead-letter routing

- **WHEN** a consumer's delivery policy sends a terminally failed event to its dead-letter destination
- **THEN** RabbitMQ retains it in that consumer's durable dead-letter queue
- **AND** the other consumer's queue and dead-letter destination are unaffected.

#### Scenario: Rejected message reaches its consumer dead-letter queue

- **WHEN** a consumer rejects its delivery with requeue disabled
- **THEN** RabbitMQ routes the message to that consumer's durable dead-letter queue
- **AND** the other consumer's queue and dead-letter queue remain unaffected.

#### Scenario: Existing queue has incompatible declaration arguments

- **GIVEN** a queue in the topology already exists with declaration arguments incompatible with RabbitMQ's declarative definitions
- **WHEN** the declarative definitions are loaded on deployment
- **THEN** RabbitMQ leaves the existing queue and its messages untouched without silently altering or deleting them.

#### Scenario: Broker restarts with queued events

- **WHEN** RabbitMQ restarts while persistent events are queued and its named data volume is retained
- **THEN** the exchange, bindings, queued events, retry queues, and dead-letter queues remain available after readiness is restored.

### Requirement: Access token contract

The contracts SHALL specify the access token core issues: a JWT signed with RS256, with claims `sub`, `role`,
`iss`, `aud`, `iat` and `exp`, a lifetime of 30 minutes and no personal data. Backends SHALL receive the
public verification key through configuration, never by calling core.

Implements: NFR-COM-03, NFR-ARC-04, NFR-SEC-01

#### Scenario: Valid claims

- **WHEN** a claims set with a UUID `sub`, role `passenger`, `iss` `core`, `aud` `metroisjustabus` and `exp` 1800
  seconds after `iat` is validated against the token claims schema
- **THEN** it passes.

#### Scenario: Personal data or unknown role in the claims

- **WHEN** a claims set that adds `email`, or that has role `admin`, is validated against the token claims schema
- **THEN** it fails.

#### Scenario: Login is specified

- **WHEN** a developer reads `POST /api/v1/sessions` in `core-v1.yaml`
- **THEN** it returns the access token on valid credentials
- **AND** it declares `401` with error code `INVALID_CREDENTIALS` for wrong credentials.

#### Scenario: Protected endpoints declare the unauthorized cases

- **WHEN** a developer reads any endpoint under `/api/v1/admin/` or any account-specific endpoint in `core-v1.yaml`
- **THEN** it requires a bearer token and declares `401` with error code `AUTHENTICATION_REQUIRED`
- **AND** each endpoint under `/api/v1/admin/` also requires role `staff` and declares `403` with error code
  `FORBIDDEN`.

#### Scenario: Keys come from configuration

- **WHEN** the deployment configuration is inspected
- **THEN** only core receives `JWT_PRIVATE_KEY`, while ticketing and notification receive `JWT_PUBLIC_KEY`
- **AND** `.env.example` holds placeholders only and no service is configured to fetch a key from core.

### Requirement: A started trip keeps its scheduled times

Core SHALL change the stop sequence, local times or `scheduled_at` of a trip only while its first stop's
`expected_at` is after now, and only by recomputing them from the trip's departure and its line's current stops
and travel times, keeping the trip's `trip_id`, service day and capacity. Once the trip has started, they SHALL
never change.

Implements: FR-NET-07, NFR-DAT-03, FR-HIS-01

#### Scenario: Line edited while a trip is running

- **GIVEN** a `scheduled` trip whose first stop's `expected_at` is before now
- **WHEN** staff change the stops or travel times of its line
- **THEN** the trip's stops, local times, `scheduled_at` and `updated_at` are unchanged.

#### Scenario: Past trips keep their history

- **GIVEN** a trip of service day `2026-12-07` that ended
- **WHEN** its line is edited on `2026-12-08`
- **THEN** reading the trip returns the stops and times it ran with.

#### Scenario: Trip not yet started

- **GIVEN** a `scheduled` trip whose first stop's `expected_at` is after now
- **WHEN** staff change the travel times of its line
- **THEN** the trip keeps its `trip_id`, service day and capacity, gets new `scheduled_at` values and a later
  `updated_at`
- **AND** `scheduled_at` never decreases along its stops.

### Requirement: Publish committed events from the outbox

Core SHALL publish every event in its outbox whose state change committed, in `occurred_at` order, as a persistent message with publisher confirms and `mandatory=True`. It SHALL mark an event as published only after the broker confirms it, keep the event pending when the publish fails, publish no later event before it from the same process, and never publish an event whose transaction rolled back.

Implements: NFR-REL-02, NFR-COM-05, NFR-COM-06, FR-NET-06, FR-DIS-06

#### Scenario: Committed change reaches the broker

- **GIVEN** core has committed a change together with its `core.disruption.registered` event in the outbox
- **WHEN** the outbox is published
- **THEN** the event is delivered to `notification.core-events.v1`
- **AND** the outbox records the event as published.

#### Scenario: Network change reaches its consumer

- **GIVEN** staff created a stop and core committed its `core.stop.created` event in the outbox
- **WHEN** the outbox is published
- **THEN** the event is delivered to `notification.core-events.v1` and not to `ticketing.core-events.v1`
- **AND** the outbox records the event as published.

#### Scenario: Rolled-back change publishes nothing

- **GIVEN** a change whose transaction rolls back after its event was written to the outbox
- **WHEN** the outbox is published
- **THEN** no message for that change reaches the broker.

#### Scenario: Broker unavailable

- **GIVEN** an event pending in the outbox and a broker that cannot be reached
- **WHEN** core tries to publish the event
- **THEN** the event stays pending in the outbox
- **AND** it is published once the broker is reachable again.

#### Scenario: Broker returns the event as unroutable

- **GIVEN** an event whose routing key has no bound queue
- **WHEN** core publishes it and the broker returns it
- **THEN** the event stays pending in the outbox and the failure is logged at error level with its `event_id`.

#### Scenario: Failed event holds back later events

- **GIVEN** pending events E1 and then E2, and a broker that nacks E1
- **WHEN** the outbox is published
- **THEN** both stay pending and E2 is not published
- **AND** once the broker accepts E1, E1 is published and then E2.

#### Scenario: Restart after the confirm and before the event is marked published

- **GIVEN** the broker confirmed an event
- **WHEN** core's publishing process stops before it records the event as published
- **THEN** on restart it publishes the event again with the same `event_id`
- **AND** each consumer applies its effect once.

#### Scenario: Two publishing processes at once

- **GIVEN** 50 pending events and two core publishing processes running against the same outbox, as during a
  deployment
- **WHEN** both publish
- **THEN** each event is delivered to its consumer queue once
- **AND** each event is marked published once.

#### Scenario: Backlog pending since before publishing started

- **GIVEN** events that have been pending for days, written before core published its outbox
- **WHEN** core's publishing process starts for the first time
- **THEN** it publishes all of them in `occurred_at` order and marks them published.

#### Scenario: Events published in occurred_at order across the change of clocks

- **GIVEN** two pending events with `occurred_at` `2026-10-25T01:30:00+01:00` (00:30Z) and
  `2026-10-25T01:10:00+00:00` (01:10Z)
- **WHEN** the outbox is published
- **THEN** the 00:30Z event is published first, although its local clock time is later.

### Requirement: Core API independent of event publishing

Core's API SHALL keep serving requests, and SHALL keep writing events to its outbox, while the broker or core's publishing process is down.

Implements: NFR-AVL-02, NFR-REL-02

#### Scenario: Core API while the broker is down

- **GIVEN** the broker or core's publishing process is down
- **WHEN** a passenger consults trips and staff creates a stop
- **THEN** both requests succeed
- **AND** the stop's `core.stop.created` event waits in the outbox.

### Requirement: Bounded retries when publishing the outbox

Core's outbox publishing SHALL wait at most 2 s per broker connection attempt, and SHALL treat a publish as failed when the broker nacks or returns the event, keeps it blocked for 30 s, or loses the connection before the confirm. It SHALL retry a failed publish after 1, 2, 4 and 8 s and then every 8 s until it succeeds, leaving every unpublished event pending, without stopping core's other background tasks.

Implements: NFR-COM-05, NFR-AVL-04

#### Scenario: Broker recovers during the backoff

- **GIVEN** a pending event and a broker that refuses the first two connection attempts
- **WHEN** core publishes the outbox
- **THEN** it retries after 1 and 2 s and publishes the event on the third attempt.

#### Scenario: Broker stays unavailable

- **GIVEN** a pending event and a broker that refuses every connection
- **WHEN** core publishes the outbox
- **THEN** it retries after 1, 2, 4 and 8 s, and then every 8 s
- **AND** the event is still pending
- **AND** core's background process keeps running.

#### Scenario: Broker blocks publishing or drops the connection before the confirm

- **GIVEN** a pending event
- **WHEN** the broker keeps publishing blocked for 30 s, or the connection is lost while core waits for the
  confirm
- **THEN** the publish fails, the event stays pending, and core retries it on a new connection after the
  backoff.

### Requirement: Consumer retry routing

RabbitMQ declarative broker definitions SHALL return a message that expires in a consumer's retry queue to that consumer's primary queue only, never through the core exchange. A message SHALL wait in a retry queue for its own delay, and never longer than 8 s.

Implements: NFR-COM-05, NFR-COM-02, NFR-DEP-03

#### Scenario: Retried event returns only to its consumer

- **GIVEN** a `core.trip.cancelled` event, which is routed to both consumers
- **WHEN** notification puts it in its retry queue with a delay of 1 s
- **THEN** after the delay it is back in `notification.core-events.v1`
- **AND** `ticketing.core-events.v1` does not receive another copy.

#### Scenario: Message without its own delay

- **WHEN** a message without an expiration reaches a consumer's retry queue
- **THEN** it returns to that consumer's primary queue within 8 s.

#### Scenario: Broker restarts while messages wait in a retry queue

- **GIVEN** a persistent message waiting in a retry queue and a retained named volume
- **WHEN** RabbitMQ restarts
- **THEN** the message is still delivered to the consumer's primary queue after its delay.

### Requirement: End-to-end event delivery guarantee

Core events SHALL be delivered to each consumer at least once and possibly out of order. Every consumer SHALL acknowledge an event only after its outcome is committed, SHALL apply an event with an already processed `event_id` no second time, and SHALL ignore a change older than the newest one it holds for the same resource. The guarantee and its sources of duplicates and reordering SHALL be documented for consumer authors.

Implements: NFR-COM-06, NFR-REL-06, NFR-REL-02

#### Scenario: Event survives every hand-off

- **GIVEN** a committed change with its event in core's outbox
- **WHEN** the event is published, confirmed, queued and consumed by notification, and the broker restarts
  while the event waits in the queue
- **THEN** notification commits the event's outcome and acknowledges it exactly once.

#### Scenario: Duplicate published after a publisher restart

- **WHEN** the same event reaches a consumer twice because core published it again
- **THEN** the consumer applies it once and acknowledges both deliveries.

#### Scenario: Retry reorders two changes to the same trip

- **GIVEN** `core.trip.delayed` at 10:00Z for a trip fails once and is retried
- **WHEN** `core.trip.cancelled` at 10:05Z for the same trip is processed before the retried event
- **THEN** the retried delayed event is recorded as stale and has no other effect.

### Requirement: Operator replay of dead-lettered events

An operator-run tool SHALL list the events in a consumer's dead-letter queue without removing them, and replay all of them or one `event_id` on request. A replayed event SHALL go only to that consumer's primary queue, with its original body and message properties, and without `expiration`, `retry_count` or dead-letter history. Nothing SHALL replay events automatically.

Implements: NFR-COM-05, NFR-COM-06, NFR-REL-02, NFR-OBS-05

#### Scenario: List dead-lettered events

- **WHEN** an operator lists `notification.core-events.v1.dlq`
- **THEN** the tool prints, for each message, its `event_id`, `event_type`, `correlation_id`, `retry_count` and dead-letter reason, without any credential
- **AND** the dead-letter queue still holds the same messages in the same order

#### Scenario: Replay reaches its own consumer only

- **WHEN** an operator replays a dead-lettered `core.trip.cancelled` event from `notification.core-events.v1.dlq`
- **THEN** the event appears in `notification.core-events.v1` with its original body and `event_id`
- **AND** `ticketing.core-events.v1` receives no copy
- **AND** the message is gone from the dead-letter queue

#### Scenario: Replayed event gets the full retry budget

- **WHEN** an event dead-lettered after its fourth retry (`retry_count` 4) is replayed
- **THEN** the replayed event in the primary queue carries no `retry_count`, `expiration` or dead-letter headers
- **AND** if the consumer fails on it again, the event is retried with backoff instead of going straight back to the dead-letter queue

#### Scenario: Replay of a single event

- **WHEN** an operator replays one `event_id` from a dead-letter queue that holds several events
- **THEN** only that event is replayed, and the others stay in the dead-letter queue in their original order

#### Scenario: Replayed event already processed

- **WHEN** a replayed event has an `event_id` the consumer already processed, or is older than the newest change the consumer holds for that resource
- **THEN** the consumer acknowledges it without applying it again

### Requirement: Dead-lettered event removed only after confirmed replay

The replay tool SHALL remove a message from the dead-letter queue only after the broker confirms its replay. It SHALL exit non-zero, naming the `event_id`, and leave every unconfirmed message in the dead-letter queue when the broker is unreachable or does not confirm the replay.

Implements: NFR-REL-02, NFR-COM-05, NFR-COM-06

#### Scenario: Broker down during replay

- **WHEN** the broker is unreachable or does not confirm a replayed event
- **THEN** the tool exits with a non-zero status and an error naming the `event_id`
- **AND** that event is still in the dead-letter queue

#### Scenario: Tool stopped between confirm and removal

- **WHEN** the tool stops after the broker confirmed a replay and before the dead-letter message was removed
- **THEN** the event is both in the primary queue and still in the dead-letter queue
- **AND** replaying it again is applied by the consumer at most once, because the consumer deduplicates on `event_id`

### Requirement: Core background tasks run independently

Core SHALL run its background tasks, publishing the outbox and purging it, in one process separate from its API, each task on its own interval. A failure or an unexpected error in one task SHALL be logged and retried on that task's backoff, and SHALL NOT delay, stop or restart another task.

Implements: NFR-AVL-02, NFR-AVL-04

#### Scenario: Publishing fails while the purge is due

- **GIVEN** a broker that cannot be reached, a pending event, and an event published 8 days ago
- **WHEN** the outbox purge falls due
- **THEN** the purge deletes the event published 8 days ago on time
- **AND** core keeps retrying the pending event, which stays pending.

#### Scenario: Unexpected error in one task

- **GIVEN** the outbox purge fails with an unexpected error
- **WHEN** core's background process keeps running
- **THEN** the error is logged at error level with the task's name
- **AND** pending events are still published
- **AND** the purge runs again after its backoff.

#### Scenario: Background process restarted

- **GIVEN** core's background process stopped while events were pending
- **WHEN** it starts again
- **THEN** it publishes the pending events without any manual step.

### Requirement: Core background process health

Core's background process SHALL report healthy to its container healthcheck while no task has failed 5 consecutive runs, and unhealthy within 15 s once a task has, or once the process stops making progress. It SHALL report healthy again after that task succeeds. Core's own `GET /health` SHALL NOT depend on the background process or the broker.

Implements: NFR-OBS-04, NFR-AVL-04, NFR-AVL-02

#### Scenario: Publishing keeps failing

- **GIVEN** a pending event and a broker that refuses every connection
- **WHEN** publishing has failed 5 consecutive runs
- **THEN** the background process's healthcheck fails within 15 s
- **AND** the process keeps running and retrying
- **AND** core's `GET /health` still reports ready.

#### Scenario: Publishing recovers

- **GIVEN** the background process reports unhealthy because publishing kept failing
- **WHEN** the broker is reachable again and the pending event is published
- **THEN** the healthcheck passes again.

#### Scenario: Missing configuration

- **GIVEN** `CORE_DATABASE_URL` or `RABBITMQ_URL` is not set
- **WHEN** the background process starts
- **THEN** it exits with a non-zero status and logs the name of the missing variable, never a value.

### Requirement: Outbox retention

Core SHALL delete each outbox event that has been published for more than 7 days of elapsed time, checking at least every hour, and SHALL never delete an event that is not published.

Implements: NFR-DAT-01

#### Scenario: Purge keeps unpublished and recent events

- **GIVEN** event A published 8 days ago, event B published 6 days ago and event C pending for 30 days
- **WHEN** the outbox purge runs
- **THEN** A is deleted
- **AND** B and C are kept.

#### Scenario: Large number of expired events

- **GIVEN** 2,500 events published more than 7 days ago
- **WHEN** the outbox purge runs
- **THEN** all 2,500 are deleted by the end of that run
- **AND** events committed meanwhile are still published.

#### Scenario: Seven days counted in elapsed time across the change of clocks

- **GIVEN** an event published at `2026-10-18T12:00:00Z` (13:00 in Lisbon)
- **WHEN** the outbox purge runs at `2026-10-25T12:30:00Z` (12:30 in Lisbon, after the change of clocks)
- **THEN** the event is deleted, because 7 days and 30 minutes have elapsed, although the Lisbon clock shows
  less than 7 days.

#### Scenario: Database unavailable during the purge

- **GIVEN** core's database cannot be reached when the outbox purge is due
- **WHEN** the purge runs
- **THEN** it fails without deleting any pending event
- **AND** it runs again after its backoff.

### Requirement: Core data retention policy

Core SHALL document, for each type of data it stores, what ends its active life, how long it is then kept, what happens at the end, what enforces it, and why.

Implements: NFR-DAT-01

#### Scenario: Every core table has a policy

- **WHEN** core's migrations create a table
- **THEN** core's data retention document has a row for that table, with those five items.

### Requirement: Outbox publishing is observable

Core SHALL log one structured line for each published or failed event, with its `event_id`, `event_type` and `correlation_id`. It SHALL log a warning naming the oldest pending event when that event has been pending for more than 60 s, at most once a minute. Publishing logs SHALL NOT contain event data.

Implements: NFR-OBS-01

#### Scenario: Publishing lags

- **GIVEN** a broker that cannot be reached and an event pending for 61 s
- **WHEN** core tries to publish
- **THEN** it logs a warning with that event's `event_id`, `correlation_id` and age
- **AND** it does not repeat the warning within the next minute.

#### Scenario: Publishing keeps up

- **GIVEN** the oldest pending event has been pending for 59 s
- **WHEN** core publishes
- **THEN** no lag warning is logged.

#### Scenario: Event data stays out of the logs

- **WHEN** core publishes a `core.account.deleted` event
- **THEN** its log line has the `event_id`, `event_type` and `correlation_id`
- **AND** no field of the event's `data`.

### Requirement: Published messages carry their event type

Core SHALL send each event it publishes from its outbox with the event's `event_type` as the AMQP message type.

Implements: FR-NET-06, FR-DIS-06, NFR-OBS-01

#### Scenario: Message carries the event type

- **WHEN** core publishes an event of type `core.trip.cancelled`
- **THEN** the delivered message's type is `core.trip.cancelled`.

### Requirement: Deployed event path recovers from broker and consumer failures

On the deployed Compose stack, an event that core has committed SHALL reach each consumer that is subscribed to it after a broker restart, after that consumer was stopped, and after the broker was down when the change was made, without manual intervention and with its effect applied once. Recovery SHALL be verified by automated tests that stop, start and restart the real containers.

Implements: NFR-TST-06, NFR-TST-02, NFR-REL-02, NFR-AVL-04

#### Scenario: Event waits in its queue through a broker restart

- **GIVEN** a passenger subscribed to a line, and `notification-worker` stopped
- **WHEN** staff registers a disruption on that line, its event is in notification's queue, the broker is restarted with its volume kept, and `notification-worker` is started again
- **THEN** within 60 s of the worker becoming healthy the passenger has exactly one notification for that disruption.

#### Scenario: Notification consumer down while events are published

- **GIVEN** a passenger subscribed to a line, and `notification-worker` stopped
- **WHEN** staff registers a disruption on that line and `notification-worker` is started again
- **THEN** within 60 s of the worker becoming healthy the passenger has exactly one notification for that disruption.

#### Scenario: Ticketing down while a trip changes

- **GIVEN** a trip that ticketing already holds with capacity 50, and the `ticketing` container stopped
- **WHEN** staff overrides that trip's capacity to 70 and `ticketing` is started again
- **THEN** within 60 s of ticketing becoming healthy its occupancy for that trip reports capacity 70.

#### Scenario: Broker down when the change is made

- **GIVEN** a passenger subscribed to a line, and `rabbitmq` stopped
- **WHEN** staff registers a disruption on that line
- **THEN** core accepts it with `201`
- **AND** when `rabbitmq` is started again, within 60 s of the broker and `notification-worker` becoming healthy the passenger has exactly one notification for that disruption, without any container being restarted by hand.

### Requirement: Functions without events stay available while the broker is down

While the broker is down, every function that does not depend on event delivery SHALL keep working: consulting lines, stops, timetables and trips in core, signing in, buying a ticket and validating it on a trip that ticketing already holds. Only the delivery of events SHALL wait for the broker. This SHALL be verified by automated tests against the deployed stack with `rabbitmq` stopped.

Implements: NFR-AVL-02, NFR-TST-06, NFR-TST-02

#### Scenario: Consultation while the broker is down

- **GIVEN** `rabbitmq` is stopped
- **WHEN** a client reads the lines, a line's timetable, a stop's departures and a trip from core
- **THEN** every request answers `200` with the seeded data.

#### Scenario: Purchase and validation while the broker is down

- **GIVEN** `rabbitmq` is stopped, and a trip that ticketing already holds
- **WHEN** a signed-in passenger buys a ticket and validates it on that trip, each with an `Idempotency-Key`
- **THEN** the purchase answers `201` with an issued ticket and the validation is accepted
- **AND** the trip's occupancy in ticketing counts the boarding.

#### Scenario: Access rules still apply while the broker is down

- **GIVEN** `rabbitmq` is stopped
- **WHEN** a client without a token tries to buy a ticket
- **THEN** ticketing answers `401` and creates no ticket.
