# Proposal

## Why

Core's tables for stops, lines and their stop sequence exist since `004_network.sql`, and the six staff operations
on them are specified in `core-v1.yaml`, but none is implemented: staff cannot build the network, so schedules
(FEAT-CORE-04), passenger consultation (FEAT-CORE-05), disruptions (FEAT-CORE-06) and the staff screens
(FEAT-WEB-06, #61) have no data to work with. This change (FEAT-CORE-03, issue #50) implements network management
now that the staff role check exists (FEAT-CORE-02), and fixes the consistency rules the contract left open:
when a line may be deactivated, what keeps a stop "in use", repeated stops in a sequence, case of line codes, and
concurrent edits.

Schedule planning happens outside the system and is its source of truth: core records the network staff enter and
rejects inconsistent data, but never generates or rewrites schedules by itself.

Requirements: FR-NET-01 (Must), FR-NET-02 (Must), FR-NET-05 (Should), FR-NET-06 (Must), FR-NET-07 (Should),
NFR-SEC-01 (Must), NFR-REL-02 (Must)

## What Changes

- Implement staff creation, update and deactivation of stops (`/api/v1/admin/stops`) and lines with their ordered
  stop sequence (`/api/v1/admin/lines`). Deactivation is permanent retirement: there is no reactivation, and a
  deactivated stop or line can no longer be updated (`422 STOP_NOT_ACTIVE`, `422 LINE_NOT_ACTIVE`, new).
  Temporary closures stay disruptions of type diversion
  (FEAT-CORE-06).
- Add staff list endpoints `GET /api/v1/admin/stops` and `GET /api/v1/admin/lines` with an optional `status`
  filter, returning deactivated items as well. The public lists (FEAT-CORE-05) stay active-only.
- Consistency rules (FR-NET-05):
  - names and codes are trimmed, and blank values are rejected;
  - line codes are unique regardless of case and stored as entered;
  - every stop has a latitude and a longitude;
  - a sequence may not name the same stop twice in a row; non-adjacent repeats (circular and out-and-back lines)
    are accepted;
  - every stop of a sequence exists and is active.
- A stop is in use, and cannot be deactivated (`422 STOP_IN_USE`), while it is in the sequence of an active line,
  a scheduled trip still has to serve it or use it as an alternative stop, or a planned or active disruption
  names it as an alternative stop.
- A line cannot be deactivated while it has scheduled trips that have not finished running (`422 LINE_IN_USE`,
  new). Staff withdraw its schedules first (FEAT-CORE-04).
- A new stop sequence affects only schedules created afterwards; existing schedules whose sequence no longer
  matches are marked outdated (FR-NET-07). Core never creates or changes a schedule for this.
- Repeating a deactivation returns the current state; an update that changes nothing returns the current state.
  Neither produces an event.
- Every change writes its `core.stop.*` or `core.line.*` event to the outbox in the same transaction. Publishing
  from the outbox stays with FEAT-CORE-07.
- Concurrent writes are serialized by row locks so that no active line ever holds a deactivated stop.
- Contract: the six operations are marked implemented; `deactivateLine` gains `422 LINE_IN_USE`; `updateLine`
  gains `422 LINE_NOT_ACTIVE` next to `STOP_NOT_ACTIVE`; `updateStop` gains `422 STOP_NOT_ACTIVE`; the two staff
  list operations are added; stop coordinates become required. Because no client sends stops yet, the stricter
  stop input is coordinated in this change rather than versioned.
- Out of scope: reactivation, public network reads (FEAT-CORE-05), schedules (FEAT-CORE-04), the outbox relay
  (FEAT-CORE-07), audit trail of staff changes (FEAT-CORE-08), optimistic locking of line edits.

## Capabilities

### New Capabilities

- `network-management`: staff management of stops and lines with their stop sequence, the consistency rules of
  network data, the effect of sequence changes on existing schedules, and the network change events written to
  the outbox (FR-NET-01, FR-NET-02, FR-NET-05, FR-NET-06 for stops and lines, FR-NET-07).

### Modified Capabilities

None. The rules in `platform-foundation` (database constraints, per-event-type schemas, event routing of
`core.stop.#` and `core.line.#` to notification) already cover what this change relies on.

## Impact

- **core** (owner of `network-management`): new `core/network/` module (handler, service, repository) registered
  in `core/app.py`, reusing `require_auth("staff")` and `Outbox.append`.
- **Migration**: `008` adds a unique index on `lower(code)` of `lines`, CHECK constraints that names and codes are
  stored trimmed, and `NOT NULL` on stop latitude and longitude. Additive for the previous release, which never
  writes stops or lines; rollback file drops them.
- **contracts/**: `openapi/core-v1.yaml` (six operations implemented, `LINE_IN_USE`, `LINE_NOT_ACTIVE`,
  `STOP_NOT_ACTIVE` on `updateStop`, two admin list operations,
  `StopInput` requires coordinates, `STOP_IN_USE` description); `schemas/stop-v1.schema.json` coordinates no
  longer nullable. Event schemas of `core.stop.*` and `core.line.*` reference the Stop and Line schemas and change
  with them; their `event_version` stays because no event of these types has been published yet.
- **Events**: `core.stop.created`, `.updated`, `.deactivated`; `core.line.created`, `.updated`, `.deactivated`
  are written to the outbox, delivered once FEAT-CORE-07 adds the relay.
- **ticketing**: not affected (binds only `core.trip.#`).
- **notification**: no code change; it binds network events and receives them once the relay exists. Owner is
  informed of the non-nullable coordinates.
- **web**: no code change; FEAT-WEB-06 (#61) builds the staff network screens against these endpoints. Suggested
  for web: ask staff to confirm before saving a sequence that repeats a stop.
- **FEAT-CORE-04**: publishing a schedule must lock its line and check that it is active, so a line cannot be
  deactivated while one of its schedules is being published.
- **FEAT-CORE-06**: registering or updating a diversion must lock its alternative stops and check that they are
  active, so a stop cannot be deactivated while a diversion naming it is being saved.
- **Tests**: unit tests for the network service rules; integration tests against PostgreSQL for the endpoints,
  migration `008` constraints, outdated marking and the concurrent deactivation race; contract tests of
  responses and outbox events against `core-v1.yaml` and the event schemas.
- **Documents**: README section on managing the network as staff. No ADR: no project-wide decision, component or
  technology is added.
- **Deployment configuration**: none; migration `008` runs in the existing core migrate step.
