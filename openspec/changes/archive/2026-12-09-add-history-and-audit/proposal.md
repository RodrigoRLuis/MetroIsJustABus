# Proposal

## Why

Core already keeps its operational history. Nothing deletes a trip, schedule, stop, line or disruption, and a trip
that has started is never rewritten (TD-016 of `add-core-schema-and-contracts`, TD-003 of
`add-disruption-management`). Three things are still missing for FEAT-CORE-08 (issue #55):

- **Nothing proves the history is kept.** A few tests cover parts of it (`test_fr_his_01_*` in the disruption and
  trip suites). None covers a withdrawn schedule, a schedule change after a trip has started, or deactivated stops
  and lines staying readable.
- **No retention policy covers staff changes.** NFR-DAT-01 asks for a lifecycle for every type of data.
  `docs/data-retention.md` (from FEAT-CORE-07) covers the outbox, but not a record of who changed what.
- **Staff changes leave no record of who made them.** An event shows what changed but not who changed it, and
  drafts and discarded schedules write no event at all. Outbox rows are deleted after 7 days (FEAT-CORE-07).

Issue #124 asked how staff consult past activity (FR-HIS-02). The answer on the issue is option (b): each component
serves reads of its own data, and web combines them. Core's part is an audit read and a stop filter on the trip list.

Requirements: FR-HIS-01 (Must), FR-HIS-02 (Should), FR-HIS-03 (Should), NFR-DAT-01 (Must), NFR-SEC-01 (Must),
NFR-SEC-06 (Must), NFR-DAT-03 (Must)

## What Changes

- **Audit trail.** A new table, `audit_entries`. Each committed staff write adds one row, in the same transaction
  as the change, and the row stores:
  - the actor's account id;
  - the entity and the action;
  - the correlation id;
  - the resulting snapshot that the response returns.

  Exactly 14 operations write an entry:
  - stops: `createStop`, `updateStop`, `deactivateStop`;
  - lines: `createLine`, `updateLine`, `deactivateLine`;
  - schedules: `createSchedule`, `publishSchedule`, `withdrawSchedule`;
  - trips: `overrideTripCapacity`;
  - disruptions: `registerDisruption`, `updateDisruption`, `resolveDisruption`, `withdrawDisruption`.

  Each command writes one entry, however many trips it affects. These write no entry: no-ops, replays of an
  `Idempotency-Key`, rejected requests, previews, reads and logins. If the entry cannot be written, the whole
  change rolls back with `503`.
- **Append-only in the database.** The migration takes `UPDATE` and `DELETE` on `audit_entries` away from `core_app`.
  It gives back `UPDATE` on `actor_account_id` only, which anonymisation needs.
- **Retention.** A daily `core-worker` task sets `actor_account_id` to null on entries older than 2 years. The record
  of the change itself is kept indefinitely. `docs/data-retention.md` gains the row for `audit_entries`.
- **Audit read.** New `GET /api/v1/admin/audit-entries`, for staff only. It filters by time range, entity type,
  entity id and actor, and pages with a cursor, newest first. The actor is returned as an account id only.
- **Trips at a stop.** `GET /api/v1/trips` gains an optional `stop_id` filter: the trips that call at that stop.
  The change is additive, so the API version stays the same.
- **History proven by tests.** These are acceptance tests for FR-HIS-01 and NFR-DAT-03:
  - a withdrawn schedule keeps its trips;
  - a started or finished trip is not rewritten by a line edit, a schedule change or a disruption;
  - resolved and withdrawn disruptions, and deactivated stops and lines, stay readable;
  - one of these trips runs past midnight and one runs across a daylight-saving change.
- **Out of scope:**
  - the staff disruption list (#123), done in FEAT-CORE-06;
  - ticketing's and notification's own history reads, owned by those components;
  - web's combined screen;
  - names or emails of actors;
  - an audit of passenger actions or logins.

## Capabilities

### New Capabilities

- `history-audit`: core's history and its audit trail:
  - operational records are kept, and trips that have started are never rewritten;
  - staff changes are recorded and cannot be changed;
  - the audit's retention and anonymisation;
  - staff read the audit.

### Modified Capabilities

- `platform-foundation`: "Trip read endpoints" adds the optional `stop_id` filter to `GET /api/v1/trips`.

## Impact

- **Owner:** core, for every capability here. No other component changes code. Web can use the new reads later,
  through a change of its own.
- **Code:**
  - new `core/audit/`: the `AuditLog` writer, the repository and the read service, the handler, and the
    anonymisation task;
  - `core/network`, `core/schedules`, `core/trips` and `core/disruptions`: each staff service takes an `AuditLog`,
    and its handlers bind it to `g.principal.account_id`;
  - `core/trips/repository.py`: the `stop_id` filter;
  - `core/worker.py` (from FEAT-CORE-07): registers the daily task;
  - `core/app.py`: registers the audit blueprint.
- **Contracts:**
  - new `contracts/schemas/audit-entry-v1.schema.json`;
  - `contracts/openapi/core-v1.yaml`: the `listAuditEntries` path, an `AuditEntryPage` schema, and the `stop_id`
    parameter of `listTrips`;
  - `tests/test_contracts.py`.

  All of it is additive, and no event changes.
- **Events:** none is added or changed. An entry's `correlation_id` links it to the events of the same command.
- **Migration:** `core/migrations/012_audit_entries.sql` and its rollback. 012 is the next free number after
  FEAT-CORE-07's `011_outbox_retention`. The migration creates the table and its two indexes, and changes the
  privileges. The rollback drops the table, and with it the audit trail.
- **Tests:**
  - unit tests of the services with a fake `AuditLog`, and of the anonymisation task with an injected clock;
  - integration tests against real PostgreSQL: the 14 operations, the privileges, the read and the trip filter;
  - the history tests, and the contract tests.
- **Documents:**
  - `docs/data-retention.md`: the `audit_entries` row;
  - `README.md`: a section on the audit trail for staff, next to the disruption management section.
- **Deployment:** no new variable or service. The task runs inside the existing `core-worker`, and the migration runs
  when core starts.
- **Branch:** `feat/add-history-and-audit`, based on `main`. It was developed stacked on `feat/add-event-publishing`
  (FEAT-CORE-07, #127) and `feat/add-disruption-management` (#116), and rebuilt on `main` once both were
  squash-merged (`review.md`, "History rebuilt on `main` before the PR").
