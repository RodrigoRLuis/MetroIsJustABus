# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- **Staff writes.** Each staff write runs in one handler → service → repository call on one connection, inside
  `core.database.connect()`. That function has a 150 ms statement timeout and turns database failures into
  `DependencyUnavailable` (`503`). The services and their staff commands are:
  - `NetworkService`: stops and lines;
  - `ScheduleService`: `create`, `publish`, `withdraw`;
  - `TripService.override_capacity`;
  - `DisruptionWriter`: `register`, `update`, `resolve`, `withdraw`.
- **Events.** Each service takes an `Outbox` collaborator built on the same connection, and writes the event after
  the state change. Branches that change nothing return before the event: an unchanged update, a repeated
  deactivation, a repeated publication or withdrawal, the same capacity again, a replayed `Idempotency-Key`. Two
  commands change state without an event: `ScheduleService.create` (a draft), and withdrawing a draft (TD-006 of
  `add-schedules-and-trips`). `ScheduleService.create` takes no correlation id today.
- **Privileges.** Migration `002` grants `core_app` `SELECT, INSERT, UPDATE, DELETE` through default privileges on
  every later table. `core_app` has no `TRUNCATE`.
- **Actor.** `require_auth(role="staff")` sets `g.principal`, which holds `account_id` (a UUID) and `role`, before
  any business logic. Staff accounts come only from the bootstrap command, and staff cannot delete their own
  account (`accounts` spec).
- **The trip list.** `GET /api/v1/trips` is public (FR-INF-09). It is ordered by `(updated_at, id)` with a versioned
  base64 cursor. `trip_stop_times` has an index on `(stop_id, expected_at)`.
- **History already kept.** Core never deletes trips, schedules, stops, lines or disruptions (TD-016 of
  `add-core-schema-and-contracts`). The planner and the disruption rebuild never rewrite a trip or stop that has
  passed (TD-004 of `add-schedules-and-trips`, TD-003 of `add-disruption-management`). Tests that already carry
  FR-HIS-01:
  - `test_fr_his_01_passed_stops_and_finished_trips_frozen`;
  - `test_fr_his_01_past_trip_reads_as_it_ran_after_line_edit`;
  - `test_fr_his_01_resolved_disruption_is_timetable_notice`;
  - `test_fr_his_01_resolve_after_trips_ran_changes_nothing`.
- **What the base branches bring.**
  - FEAT-CORE-07 (`add-event-publishing`): `core-worker`, which runs periodic tasks that are isolated from one
    another (ADR 013). It also brings migration `011_outbox_retention`, `docs/data-retention.md`, and outbox rows
    deleted 7 days after publication.
  - FEAT-CORE-06 (`add-disruption-management`, task 8): `listAdminDisruptions` and `getAdminDisruption`, which
    serve disruptions in any status.

## Goals / Non-Goals

**Goals:**

- Answer "who changed this, when, and to what?" for every staff change in core, with a record that core itself
  cannot rewrite.
- Keep the record of the change indefinitely, but not the personal link to the staff member.
- No change to how staff writes behave, except that they now also fail when the audit entry cannot be written.

**Non-Goals:**

- A before/after diff stored per entry. A diff is the difference between consecutive entries of one entity.
- Auditing reads, logins, previews or passenger actions.
- Showing names or emails of actors.
- An audit of ticketing or notification data: each owns its own history (FR-HIS by owner).
- Protecting the trail from the database owner role: migrations run as that role, and it is trusted.

## Decisions

### TD-001: One audit table, written by the service in the staff change's transaction

Serves FR-HIS-03 and FR-HIS-01.

A new table, `audit_entries`. The staff service writes one row per committed command, on the connection that holds
the change and its outbox rows. The entry is therefore committed together with the change and its events, or not
at all (invariant 3). A failed insert raises `DependencyUnavailable`, like `Outbox.append`, so the whole request
answers `503` and rolls back.

Alternatives rejected:

- **An actor column on `outbox_events`.** It does not fit the shape of the data:
  - one line edit writes 1 line event plus thousands of trip events;
  - a draft schedule and a discarded draft write no event at all;
  - outbox rows are deleted 7 days after publication (FEAT-CORE-07), so the trail would vanish with them.
- **Database triggers on each table.** They have three problems:
  - a recompute would write thousands of rows, one per trip update, and not one per command;
  - the actor would reach the trigger through a session variable that every handler must remember to set;
  - the rules about what counts as a command would live in SQL, away from the services that define them.

### TD-002: Exactly 14 commands write an entry, one each, when they change state

Serves FR-HIS-03.

| Operation | `entity_type` | `action` |
|---|---|---|
| `createStop`, `updateStop`, `deactivateStop` | `stop` | `created`, `updated`, `deactivated` |
| `createLine`, `updateLine`, `deactivateLine` | `line` | `created`, `updated`, `deactivated` |
| `createSchedule`, `publishSchedule`, `withdrawSchedule` | `schedule` | `created`, `published`, `withdrawn` |
| `overrideTripCapacity` | `trip` | `capacity_overridden` |
| `registerDisruption`, `updateDisruption`, `resolveDisruption`, `withdrawDisruption` | `disruption` | `registered`, `updated`, `resolved`, `withdrawn` |

The rule is "the command changed stored state". That is not the same as "the command wrote an event":

- `createSchedule` and the withdrawal of a draft write an entry but no event.
- Every branch that returns before writing anything also returns before the entry:
  - an unchanged update or capacity;
  - a repeated deactivation, publication or withdrawal;
  - a replayed `Idempotency-Key`.
- Rejected requests raise before the write. Any partial write rolls back with the transaction.

The trips that a command recomputes or rebuilds get no entry of their own. The command's `correlation_id` ties the
entry to every event that the command wrote, trip events included.

Not recorded: `previewDisruption`, reads, logins (`createSession`) and passenger account operations. None of them
is a staff change. A login record would also be new personal data with no requirement behind it.

### TD-003: An entry holds the resulting snapshot, not a diff

Serves FR-HIS-03, FR-HIS-02 and NFR-DAT-03.

| Column | Type | Notes |
|---|---|---|
| `audit_entry_id` | `UUID` primary key | a random UUID, generated as in core's other tables |
| `occurred_at` | `TIMESTAMPTZ NOT NULL` | the service's injected clock, the same `now` that the change's `updated_at` and its events carry |
| `actor_account_id` | `UUID NULL` | no foreign key: entries outlive accounts, and anonymisation sets it to null |
| `entity_type` | `TEXT NOT NULL`, check in the five types | |
| `entity_id` | `UUID NOT NULL` | |
| `action` | `TEXT NOT NULL`, check in the eight actions | |
| `correlation_id` | `TEXT NOT NULL` | |
| `snapshot` | `JSONB NOT NULL` | exactly the response body of the request |

The snapshot of each operation:

- stop: `stop-v2`;
- line: `line-v2`;
- schedule: the `ScheduleDetail` that `createSchedule` returns, and `schedule-summary-v2` for publication and
  withdrawal;
- trip: `trip-v1`;
- disruption: `disruption-v1`.

The service already computes this value for the response, so storing it costs nothing. It is also the form staff
see in every other read.

Alternative rejected: storing before and after values per entry. That needs the old row in every command, and
doubles the storage. Two consecutive entries of one entity give the same diff.

Indexes:

- `occurred_at`: the unfiltered read, the time-range filters and the anonymisation;
- `(entity_type, entity_id, occurred_at)`: the history of one entity.

The actor filter has no index of its own. Staff writes are a few hundred a day at most, so scanning the time index
stays inside the statement timeout (see Risks).

### TD-004: Append-only through privileges

Serves FR-HIS-03, FR-HIS-01 and NFR-SEC-06.

Migration `012` runs these statements after creating the table:

- `REVOKE UPDATE, DELETE ON audit_entries FROM core_app`;
- `GRANT UPDATE (actor_account_id) ON audit_entries TO core_app`.

`core_app` keeps `SELECT` and `INSERT`, and it has never had `TRUNCATE`. The anonymisation can set the actor,
because a column-level `UPDATE` grant also allows the `WHERE` clause to read the columns that `SELECT` covers.

Alternatives rejected:

- **Application discipline only.** Nothing would stop a later bug, or a future statement, from editing history.
- **A `BEFORE UPDATE OR DELETE` trigger that raises.** It gives the same guarantee as the privileges, but with more
  code. The owner role, which runs migrations, could still disable it, just as it can re-grant.

Accepted gap: the column grant lets `core_app` set the actor to any value, not only to null. Only the anonymisation
statement updates that column, and a test asserts it is the only `UPDATE` on `audit_entries` in core's code.

### TD-005: `AuditLog` is a per-request collaborator bound to the actor

Serves FR-HIS-03 and NFR-SEC-01.

`core/audit/log.py` defines `AuditLog(connection, actor_account_id)` with this method:

```python
record(entity_type, entity_id, action, snapshot, occurred_at, correlation_id)
```

Each staff service takes it like `Outbox`, through a `Protocol`, so unit tests pass a fake that records calls.

- Each handler's `service()` factory gains an optional `actor` argument. Staff write handlers pass
  `g.principal.account_id`.
- Public and staff reads build the service without an `AuditLog`. A write without one fails an assertion, the
  pattern `TripService` already uses for its optional outbox.
- `ScheduleService.create` gains a `correlation_id` argument and takes `now` once, as the other commands already do.

Alternatives rejected:

- **An `actor_account_id` argument on every command method.** It changes 14 signatures and every call in the tests,
  to carry a value that is the same for the whole request.
- **Reading `flask.g` in the service.** Services hold no HTTP state (project conventions).

### TD-006: The actor is anonymised after two years; the change is kept

Serves NFR-DAT-01, NFR-SEC-06 and FR-HIS-01.

`actor_account_id` links to a staff account's email in `accounts`, so it is personal data. GDPR storage limitation
asks that it is kept no longer than needed to answer "who did this?". The record of what changed names no person,
and it is the history that FR-HIS-01 asks for.

The new task `core/audit/anonymise.py` runs in `core-worker` (FEAT-CORE-07) with a 24 h interval:

1. It computes the cutoff from the injected clock: now, minus two calendar years, in UTC. If now is 29 February,
   the cutoff is 28 February.
2. It repeats the statement below, each run in its own transaction, until it updates fewer rows than the batch
   size:

   ```sql
   UPDATE audit_entries SET actor_account_id = NULL
   WHERE audit_entry_id IN (
     SELECT audit_entry_id FROM audit_entries
     WHERE occurred_at < %(cutoff)s AND actor_account_id IS NOT NULL
     ORDER BY occurred_at LIMIT 500)
   ```

Why this works:

- Rows already set to null no longer match, so a repeat run, or a run that two workers start at once, changes
  nothing more.
- A failed run leaves the batches it committed, and the next run continues from there. Its error is handled by the
  worker's per-task isolation and backoff (ADR 013), so other tasks keep running.
- A batch of 500 on the `occurred_at` index stays well inside the 150 ms statement timeout.

Alternatives rejected:

- **Deleting entries after two years.** That loses the history that FR-HIS-01 requires core to keep.
- **A stated limit without enforcement.** It is kept only as the fallback if time runs out before the final
  delivery. The `review.md` claim would then be DEFERRED, with a follow-up issue.
- **Anonymising when a staff account is deleted.** Core has no staff account deletion, so a time limit is the
  only trigger.

`docs/data-retention.md` gains this row:

| Data | Closed by | Kept | At the end | Enforced by | Why |
|---|---|---|---|---|---|
| `audit_entries` | the staff command | indefinitely; the actor for 2 years | `actor_account_id` set to null | the daily `core-worker` task | FR-HIS-01 and FR-HIS-03 need the change; the actor is personal data |

### TD-007: Past activity is served per resource, and web combines the reads

Serves FR-HIS-02.

This is option (b) of #124, already stated on the issue. Each component serves reads of its own history, and web
joins them. Core's part:

- **`GET /api/v1/admin/audit-entries` (`listAuditEntries`).**
  - Filters: `from` (inclusive) and `until` (exclusive), as instants with a time zone; `entity_type`; `entity_id`;
    `actor_account_id`; `cursor`; `limit` (1–500, default 100).
  - Order: `occurred_at` descending, then `audit_entry_id` descending. Entries never change, so a keyset cursor on
    those two fields is stable, and new entries only appear before page one.
  - Cursor: versioned base64, like the trips cursor. The encode and decode helpers in `core/trips/api.py` are
    generalised to take the key fields, so both reads share them.
  - `from` must be before `until`, as in `listAdminDisruptions` (TD-013 of `add-disruption-management`).
- **`GET /api/v1/trips?stop_id=`.** See TD-009.
- **The staff disruption list and read.** They come from FEAT-CORE-06 (#123), not from this change.

Alternative rejected: (a) one core "activity" endpoint. Core cannot include ticketing or notification data,
because it never calls them. The endpoint would also duplicate the reads above. Notification history is served by
notification.

### TD-008: The actor is returned as an account id only

Serves NFR-SEC-06 and NFR-SEC-01.

The audit read returns `actor_account_id` and never a name or email. Personal data then stays out of every audit
response and out of the web cache. Web can mark the signed-in staff member's own entries by comparing the id with
the token's `sub`. Nothing else in core resolves staff ids to people for staff today.

Alternatives rejected:

- **Returning the staff member's email or name.** Every audit response and the web cache would then hold personal
  data (NFR-SEC-06), and the two-year anonymisation (TD-006) would have to reach those copies too.
- **A staff read that resolves account ids to people.** No requirement asks for it, and it would widen the personal
  data staff can list.

### TD-009: The trip list filters by stop, and stays public

Serves FR-HIS-02.

`stop_id` adds this condition to the trip list:

```sql
EXISTS (SELECT 1 FROM trip_stop_times st WHERE st.trip_id = trips.id AND st.stop_id = %s)
```

That is the trips that have a stop time at the stop: in any status, including stops marked `not_served` by a
diversion. A trip planned at the stop and diverted away from it is part of that stop's history. The filter combines
with the other filters and the existing cursor, and the `(stop_id, expected_at)` index serves the probe. An unknown
or deactivated stop is not an error: the answer is simply the trips that exist for it.

The endpoint stays public, like the rest of the trip read (FR-INF-09). It exposes no new data, only a new way to
select it.

Alternatives rejected:

- **A staff-only `/api/v1/admin/stops/{id}/trips`.** It duplicates the trip list and its cursor.
- **Also matching `alternative_stop_id`.** That is a different question ("where did passengers go"), and web can
  ask it from the trip snapshots.

### TD-010: FR-HIS-01 is proven by tests, not new code

Serves FR-HIS-01 and NFR-DAT-03.

The behaviour exists (see Context). A new `core/tests/integration/test_history.py` adds the missing cases as
acceptance tests, at the API level, with an injected clock:

- a withdrawn schedule keeps both its finished and its future trips;
- a line edit after a trip past midnight has started;
- a schedule change after a trip across the October clock change has started;
- a disruption registered after a trip finished;
- resolved and withdrawn disruptions stay readable;
- deactivated stops and lines stay readable.

`review.md` lists these tests together with the four existing `test_fr_his_01_*` tests. If a test fails, that is a
defect in an earlier change: it is fixed there, with the spec, and not worked around here.

Alternatives rejected:

- **History tables or snapshots of trips, schedules and disruptions.** Core already keeps these rows and never
  deletes them, so a second copy would only add a way for the two to drift.
- **Relying on the four existing `test_fr_his_01_*` tests.** They do not cover a trip past midnight, the clock
  change or a withdrawn schedule, which NFR-DAT-03 asks for.

### TD-011: The contract changes are additive

Serves NFR-COM-03.

The changes to the contract:

- new `contracts/schemas/audit-entry-v1.schema.json`, whose `snapshot` is an object described per `entity_type`;
- in `core-v1.yaml`: `listAuditEntries`, an `AuditEntryPage` component, and the optional `stop_id` on `listTrips`.

No existing schema or event changes, and no version is bumped. `x-consumers: [web]`.

Alternatives rejected:

- **A new API version for the audit read.** Nothing existing changes, so a new version would only make web move
  for no reason (NFR-COM-03).
- **Publishing audit entries as a core event.** No component consumes them: the audit trail is core's own history
  (FR-HIS by owner), and a new event type would need coordinated consumers for nothing.

### Interactions across components

| Interaction | Mode | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| staff client → core, `listAuditEntries`; any client → core, `listTrips` with `stop_id` | synchronous REST: a read that staff wait for (NFR-COM-04) | `contracts/openapi/core-v1.yaml`, `contracts/schemas/audit-entry-v1.schema.json` | core: 2 s connect, 150 ms statement timeout; clients follow the consultation budget (200 ms, 1 retry after 50 ms), since GETs are idempotent | `503 DEPENDENCY_UNAVAILABLE` | reads have no effect | reads of committed rows only |
| staff client → core, the 14 writes | unchanged synchronous REST | `core-v1.yaml`, unchanged | unchanged | `503`, and no change, event or entry | unchanged: no-ops and `Idempotency-Key` replays write no entry (TD-002) | one transaction holds the change, its outbox rows and its entry |

There is no new path. The anonymisation is local to core's database. Web adopting the reads is a later web change.

### Data

- **Owner:** core.
- **Migration:** `012_audit_entries.sql` creates the table, the two indexes and the privilege changes (TD-004).
  - The previous release ignores the table. If only the image is rolled back, writes simply stop adding entries.
  - The rollback script drops the table.
- **Lifecycle and retention:**
  - an entry is created by its staff command and never deleted;
  - its actor is anonymised after 2 years (TD-006);
  - trips, schedules, stops, lines and disruptions are kept indefinitely: they are already in
    `docs/data-retention.md`, from FEAT-CORE-07, and this change only checks those rows.

## Risks / Trade-offs

- **[A failing audit insert now fails staff writes that worked before.]** → This is intended: a change without its
  record is what FR-HIS-03 rules out. The insert is one row on the same connection, so it fails only when the
  change itself would fail.
- **[The actor filter has no index.]** → Volume is small: a few hundred entries a day, about 100,000 in a year.
  The read test at that volume records its time in `review.md`. If it is slow, an index on `(actor_account_id,
  occurred_at)` is a later additive migration.
- **[Nulled entries pile up at the old end of the `occurred_at` index, and each batch scans past them.]** → At this
  volume that takes milliseconds. A partial index `WHERE actor_account_id IS NOT NULL` would fix it later.
- **[The column grant allows any actor value (TD-004).]** → A single statement in the code writes that column, and
  a test checks that.
- **[Anonymisation needs FEAT-CORE-07's worker.]** → The branch was stacked on it. FEAT-CORE-07 (#127) was merged
  to `main` before this PR opened, so the task runs in `core-worker` and the TD-006 fallback was not needed.
- **[The stack was three branches deep (#116, 07, this).]** → Task 1 refreshed it as each base moved. Once #116 and
  #127 were squash-merged, the branch was rebuilt on `main` with only this change's commits (`review.md`).

## Migration Plan

1. Bring in the bases: the staff disruption reads (#116) and `core-worker` (#127). Done first by refreshing the
   stack, then by rebuilding the branch on `main` after both were squash-merged.
2. Update the contracts and the contract tests.
3. Deploy core and `core-worker` with the same image. Migration `012` runs when core starts.
4. On the development environment:
   - check `GET /version`;
   - create and deactivate a test stop;
   - read `GET /api/v1/admin/audit-entries?entity_id=<stop>` and see two entries with the staff account's id;
   - check the worker's log for a successful anonymisation run that updated 0 rows.

**Rollback:**

- **Preferred:** redeploy the previous core image and keep migration `012`. The previous release does not know the
  table. Entries already written stay, but no new ones are written until the next deploy.
- **Full rollback:** run the `012` rollback script. It **drops `audit_entries`, and the audit trail is lost.**
  Before running it, export the table with `pg_dump --table=audit_entries` as the owner role and keep the dump
  under the same access rules as the database.
