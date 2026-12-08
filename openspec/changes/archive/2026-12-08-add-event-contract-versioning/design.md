# Design

## Context

See `proposal.md` for motivation and `specs/platform-foundation/spec.md` for required behavior.

The repository has a shared event envelope and 20 event-type schemas, currently all v1. `serialize_event` currently JSON-encodes without schema validation, and Ticketing and Notification handlers pass events directly to callbacks. The contract test loader in `testsupport/contracts.py` already resolves JSON Schema references, but it is test-only. Core's image includes `jsonschema`; Ticketing and Notification images currently include neither the event schemas nor that dependency. The existing broker routing and outbox behavior are separate from this change.

## Goals / Non-Goals

**Goals:**

- Validate envelope and event-specific payloads at Core publication and consumer handling boundaries.
- Keep runtime validation tied to the same versioned contracts used by tests.
- Detect incompatible same-version changes by comparing the pull request revision with its base.
- Preserve the existing component communication paths and event delivery design.

**Non-Goals:**

- Implement Core domain event generation for event types that currently have schemas but no production call site.
- Add or change broker workers, outbox dispatch, retry policy, queue topology, or consumer business processing.
- Change event payloads, database schemas, or communication paths as part of this proposal.

## Decisions

### TD-001: Use one shared event validator at each boundary

**Requirements:** NFR-COM-03, NFR-TST-04.

Add a runtime validator in `shared/platform_common/events.py`. It will build or cache Draft 2020-12 validators from the repository's event contract files, resolve relative `$ref` values, and use format checking. It will validate the common envelope and then the full event-type schema selected by the event type and version. Resolve from the known schema catalogue rather than constructing a path from untrusted event fields. Unknown event types, unsupported versions, malformed envelopes and invalid payloads fail explicitly; missing or invalid schema assets also fail closed.

The shared `core-event-v1` envelope schema describes the stable envelope shape and accepts positive integer `event_version` values. Each event-specific version schema pins its own exact value, so a v2 event schema can compose with the shared envelope without accepting a v1 payload.

Core validates before an event becomes publishable and `serialize_event` validates before encoding, so direct publisher calls cannot bypass validation. Ticketing and Notification validate before checking the event ID or invoking a processor; they also reject event types not assigned to that consumer by the contract metadata. Invalid events never reach processing callbacks. Keep the existing event-id deduplication order for valid events after validation.

Alternatives considered:

- Keep validation only in tests: rejected because invalid events would still cross component boundaries at runtime.
- Duplicate validators in each backend: rejected because schema resolution and error behavior could drift.
- Reuse `testsupport/contracts.py` at runtime: rejected because it is a test-support module, not a component runtime dependency.

### TD-002: Compare effective schemas with the pull request base

**Requirements:** NFR-COM-08, NFR-TST-04.

The compatibility check will compare each event's resolved schema, including its transitive referenced data schemas, in the pull request base revision and the candidate tree. A compatible change may add optional properties while preserving the version and accepting base-valid events. A breaking same-version change includes removing or renaming properties, making a property required, narrowing a type or enum, or tightening a constraint. The check rejects those edits unless the event uses a new version and schema file; prior version files remain available.

The envelope's positive-integer version constraint is intentionally broader than an event-type schema's exact version constraint. Compatibility fixtures must compose v1 and v2 event schemas with the shared envelope, retain v1, and validate v2 against its own schema. Use structural checks for the breaking changes specified in the contract, plus validation of base examples against the candidate schema. Fail closed when a changed schema keyword cannot be classified as compatible. Add focused compatibility fixtures for optional additions, each listed breaking category, and a correctly versioned breaking change. This avoids treating a small example set as proof of compatibility.

The CI job will fetch enough history to read the pull request base and pass its revision to the compatibility check. Local runs can provide the same base revision explicitly, or omit `EVENT_CONTRACT_BASE_REF` when `CI` is not `true` to default to `git merge-base` with `origin/main` (or `main`). A missing or unreadable base revision (or unset `EVENT_CONTRACT_BASE_REF` when `CI=true`) is a test error, not a reason to skip the check.

Alternatives considered:

- Validate only current examples: rejected because it can miss a newly required field, narrowed enum, or tightened constraint not represented by those examples.
- Maintain a separate checked-in snapshot registry: rejected because Git already stores the previous contract and the user selected the pull request base as the comparison point.
- Permit unclassified schema-keyword changes: rejected because that could silently weaken the versioning guarantee.

### TD-003: Package the canonical contracts with every runtime validator

**Requirements:** NFR-COM-03, NFR-TST-04.

The root `contracts/` directory is not currently copied into the Core, Ticketing or Notification images. Copy it into each image at `/app/contracts`, matching the shared validator's source-relative lookup in both the repository and image layouts. Add the same pinned `jsonschema` and date-time format support used by Core to Ticketing and Notification. Keep one canonical set of schema files; do not vendor separate copies into each component.

Alternatives considered:

- Embed or duplicate schemas in Python packages: rejected because that creates multiple sources of truth.
- Load schemas remotely: rejected because it adds a communication path and an availability dependency not needed for local contracts.

### Event interaction and failure behavior

Core publishes asynchronously to RabbitMQ for Ticketing and Notification, using the existing event contracts under `contracts/events/`. Validation is local and introduces no remote request, timeout, or retry. A validation failure prevents publication or consumer processing and raises an explicit validation error; schema-loading failures also fail closed. Existing at-least-once delivery and deduplication by `event_id` remain unchanged. Core's existing outbox transaction remains the consistency mechanism; this change adds no cross-component transaction or database migration. Broker acknowledgement and dead-letter behavior remain outside this change because consumer workers are not in scope.

## Risks / Trade-offs

- **[Contract assets are missing or incorrectly located in an image]** -> Build and test each backend image with a real contract lookup; fail closed rather than publishing or processing without validation.
- **[Compatibility checker has a false positive or false negative]** -> Compare resolved schemas, test each specified breaking category, validate base examples, and fail closed on changed keywords the checker cannot classify.
- **[Validation adds processing cost]** -> Cache loaded schemas and compiled validators; keep validation local and benchmark only if the existing event-processing target is exceeded.
- **[A consumer is deployed without support for a newly introduced version]** -> Retain old schemas and require consumer support to be deployed before Core emits a breaking new version.

## Migration Plan

1. Widen the shared envelope's `event_version` constraint to positive integers, keep existing event-specific v1 schemas unchanged, and add the shared validator and producer/consumer contract tests.
2. Package canonical contracts and validation dependencies in all three backend images, then add the pull-request-base compatibility gate.
3. Roll out the validation-capable images. No database migration or event payload change is required for this rollout.

To roll back, redeploy the previous component images and revert the compatibility-gate change if needed. Keep published contract files and any new versioned schemas in source control; do not remove a prior schema while a deployed consumer may still need it. For a future breaking event change, deploy supporting consumer versions before Core starts publishing the new event version.
