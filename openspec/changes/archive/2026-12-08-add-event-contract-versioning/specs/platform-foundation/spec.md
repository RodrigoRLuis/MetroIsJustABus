# Spec Delta

## ADDED Requirements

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
