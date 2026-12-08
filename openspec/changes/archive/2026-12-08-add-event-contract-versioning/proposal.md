# Proposal

## Why

The repository defines versioned event schemas, but Core can serialize events and consumers can handle them without validating those contracts, and the compatibility rule is not automatically enforced. This change makes the existing contracts executable at producer and consumer boundaries and protects independently deployed components from unversioned breaking changes.
Requirements: NFR-COM-03 (Must), NFR-COM-08 (Should), NFR-TST-04 (Must)

## What Changes

- Add shared runtime validation for the common event envelope and the schema selected by `event_type` and `event_version`; reject unknown versions and invalid payloads explicitly before publication or consumer processing.
- Make the required event schemas available in the Core, Ticketing and Notification images, with the runtime validation dependency installed in each component that validates events.
- Document that optional additions retain the event version, while breaking changes require a new versioned schema and retention of the previous schema.
- Add producer and consumer contract tests covering every catalogued event type and each event a consumer subscribes to, including Notification payload and processing contracts.
- Compare changed event schemas against the pull request base revision in CI so a breaking change to a schema cannot pass under the same event version.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: Define runtime validation and automated version-compatible evolution for the existing event contracts.

## Impact

- **Core:** `shared/platform_common/events.py`, event serialization/publication, and event contract tests.
- **Ticketing and Notification:** consumer validation and their contract tests. This does not add or change broker worker/delivery behavior.
- **Contracts and documentation:** `contracts/events/`, referenced event data schemas, and `contracts/README.md` versioning guidance.
- **Runtime images:** Core, Ticketing and Notification Dockerfiles and dependency manifests must include the schemas and validation library.
- **CI and verification:** `.github/workflows/ci-cd.yml` must make the pull request base revision available to the schema compatibility check. Add unit and contract tests, plus container-build verification that runtime schemas are present.
- No database migrations or new communication paths are expected. Contract changes remain subject to approval by the owners of every affected component.
