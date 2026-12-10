# history-audit Specification

## Purpose
Keeps core's operational history (trips, schedules, stops, lines and disruptions) and an append-only audit trail of
staff changes. It also defines how long the actor in that trail is kept, and how staff read the trail.

## Requirements

### Requirement: Staff changes are recorded

Core SHALL write exactly one audit entry for each staff command that changes data. The entry SHALL hold the acting
staff account's id, the entity type and id, the action, the request's correlation id, the instant of the change in
UTC, and the snapshot of the entity that the response returns. A command that changes many trips SHALL still write
exactly one entry.

Implements: FR-HIS-03, NFR-SEC-01

#### Scenario: Stop changes are recorded

- **GIVEN** staff account `A` is signed in
- **WHEN** `A` creates a stop, renames it, then deactivates it
- **THEN** core stores three entries for the stop, with actions `created`, `updated` and `deactivated`
- **AND** each entry has `entity_type` `stop`, `actor_account_id` `A`, the request's correlation id, and as
  `snapshot` the body of that request's response.

#### Scenario: Line changes are recorded

- **WHEN** staff account `A` creates a line, changes its stops, then deactivates it
- **THEN** core stores three entries with `entity_type` `line` and actions `created`, `updated` and `deactivated`,
  each with `actor_account_id` `A` and the response body as `snapshot`.

#### Scenario: Schedule changes are recorded

- **WHEN** staff account `A` creates a schedule, publishes it, then withdraws it
- **THEN** core stores three entries with `entity_type` `schedule` and actions `created`, `published` and
  `withdrawn`, each with `actor_account_id` `A` and the response body as `snapshot`.

#### Scenario: Changes that write no event are recorded

- **WHEN** staff create a draft schedule, or withdraw a schedule that was never published
- **THEN** core stores one entry for each, with action `created` or `withdrawn`, although neither writes an event.

#### Scenario: Capacity override is recorded

- **WHEN** staff account `A` overrides the capacity of a trip that has not started
- **THEN** core stores one entry with `entity_type` `trip`, the trip's id, action `capacity_overridden`,
  `actor_account_id` `A` and the trip snapshot.

#### Scenario: Disruption changes are recorded

- **WHEN** staff account `A` registers a disruption, updates it, then resolves it, and registers a second one and
  withdraws it
- **THEN** core stores five entries with `entity_type` `disruption` and actions `registered`, `updated`,
  `resolved`, `registered` and `withdrawn`, each with `actor_account_id` `A` and the response body as `snapshot`.

#### Scenario: A line edit that recomputes many trips writes one entry

- **GIVEN** a line with a published schedule of 90 service days
- **WHEN** staff change the line's travel times, so core recomputes and writes events for thousands of trips
- **THEN** core stores exactly one audit entry, for the line, with action `updated`
- **AND** the entry's `correlation_id` equals the `correlation_id` of every event written by that request.

### Requirement: Requests that change nothing are not recorded

Core SHALL write no audit entry for a staff request that changes nothing or is rejected. That covers: no-ops, a
replayed `Idempotency-Key`, rejected requests, previews, reads, logins and passenger requests.

Implements: FR-HIS-03, NFR-COM-06

#### Scenario: Repeated deactivation

- **GIVEN** a deactivated stop
- **WHEN** staff deactivate it again
- **THEN** core answers `200` with the unchanged stop and stores no audit entry.

#### Scenario: Update that changes nothing

- **WHEN** staff send a stop update, a line update, a disruption update or a capacity override whose values equal
  the stored ones
- **THEN** core answers `200` with the unchanged entity and stores no audit entry.

#### Scenario: Repeated publication or withdrawal

- **WHEN** staff publish a schedule that is already published, or withdraw one already withdrawn
- **THEN** core answers `200` and stores no audit entry.

#### Scenario: Replayed disruption registration

- **GIVEN** staff registered a disruption with `Idempotency-Key` `k1`, and core stored one entry
- **WHEN** the same request with `k1` is sent again
- **THEN** core answers with the first result and still holds exactly one entry for that disruption.

#### Scenario: Rejected request

- **WHEN** a staff request is rejected: `400 VALIDATION_ERROR`, `404`, `409 IDEMPOTENCY_CONFLICT`,
  `409 CONCURRENT_CHANGE`, `422 STOP_IN_USE` or another `422`
- **THEN** core stores no audit entry.

#### Scenario: Preview and reads

- **WHEN** staff preview a disruption, list or read any resource, or log in
- **THEN** core stores no audit entry.

#### Scenario: Passenger or anonymous caller on a staff write

- **WHEN** a caller with role `passenger`, or without a valid token, sends a staff write
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED` and stores no audit entry.

### Requirement: The change and its audit entry commit together

Core SHALL write the audit entry in the same transaction as the staff change and its events. When the entry cannot
be written, core SHALL answer `503 DEPENDENCY_UNAVAILABLE`. In that case, no part of the change, no event and no
entry SHALL be stored.

Implements: FR-HIS-03, NFR-REL-01

#### Scenario: Audit write fails

- **GIVEN** core can change stops but cannot write to `audit_entries`
- **WHEN** staff create a stop
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no stop, no `core.stop.created` event and no audit entry is stored.

#### Scenario: Audit write fails during a line edit that recomputes trips

- **GIVEN** core cannot write to `audit_entries`
- **WHEN** staff change a line's stops
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** the line, its trips and the outbox are unchanged.

### Requirement: Audit entries cannot be rewritten

The account core's application connects as SHALL be unable to delete an audit entry or change any of its columns,
except `actor_account_id`, which the anonymisation sets to null.

Implements: FR-HIS-03, FR-HIS-01, NFR-SEC-06

#### Scenario: Application role deletes an entry

- **WHEN** core's application account runs `DELETE` on `audit_entries`
- **THEN** the database refuses it with a privilege error, and the entry is kept.

#### Scenario: Application role rewrites an entry

- **WHEN** core's application account updates the `snapshot`, `action`, `entity_id` or `occurred_at` of an entry
- **THEN** the database refuses it with a privilege error, and the entry is unchanged.

#### Scenario: Application role anonymises an entry

- **WHEN** core's application account sets `actor_account_id` of an entry to null
- **THEN** the database accepts it.

### Requirement: The actor is anonymised after two years

Core SHALL, at least once a day, set `actor_account_id` to null on every audit entry whose `occurred_at` is more
than two calendar years before now, in UTC, and SHALL keep every other field of the entry indefinitely. A run
SHALL be safe to repeat and to interrupt.

Implements: NFR-DAT-01, NFR-SEC-06, FR-HIS-01

#### Scenario: Only old entries are anonymised

- **GIVEN** it is `2026-12-09T03:00:00Z`, and entries have `occurred_at` `2024-12-08T23:59:59Z`,
  `2024-12-09T03:00:00Z` and `2024-12-09T03:00:01Z`
- **WHEN** the anonymisation runs
- **THEN** only the first entry has `actor_account_id` null
- **AND** its `snapshot`, `action`, `entity_type`, `entity_id`, `occurred_at` and `correlation_id` are unchanged.

#### Scenario: Running twice changes nothing more

- **GIVEN** the anonymisation has run at `2026-12-09T03:00:00Z`
- **WHEN** it runs again at the same instant
- **THEN** it updates no entry, and every entry is as after the first run.

#### Scenario: Many old entries

- **GIVEN** 2,500 entries older than two years
- **WHEN** the anonymisation runs
- **THEN** it updates them in batches, each in its own transaction, until none is left with an actor.

#### Scenario: Database unavailable during a run

- **GIVEN** the anonymisation has committed one batch when core's database becomes unavailable
- **WHEN** the run fails
- **THEN** the committed batch stays anonymised, and no entry is half changed
- **AND** core's other background tasks keep running, and the next run anonymises the rest.

#### Scenario: Entry made during a daylight-saving change

- **GIVEN** an entry made at `2024-10-27T01:30:00Z`, inside the hour that `Europe/Lisbon` repeats
- **WHEN** the anonymisation runs at `2026-10-27T01:30:01Z`
- **THEN** the entry is anonymised, because both instants are compared in UTC.

### Requirement: Staff read the audit trail

Core SHALL serve `GET /api/v1/admin/audit-entries` to staff only. Entries SHALL be ordered by `occurred_at`
descending, then `audit_entry_id` descending, in pages linked by an opaque cursor. Each entry SHALL show the actor
as an account id only, or null once anonymised, and never a name or email.

Implements: FR-HIS-02, FR-HIS-03, NFR-SEC-01, NFR-SEC-06

#### Scenario: Staff read the newest entries

- **GIVEN** three entries stored at `09:00`, `09:05` and `09:10` UTC on `2026-12-08`
- **WHEN** staff request `GET /api/v1/admin/audit-entries`
- **THEN** core answers `200` with the entries from `09:10` to `09:00`, each conforming to the Audit entry schema
- **AND** no item holds an email or a name.

#### Scenario: Anonymised entry

- **WHEN** staff read an entry whose actor was anonymised
- **THEN** the entry shows `actor_account_id` null and its full `snapshot`.

#### Scenario: Paging through the trail

- **GIVEN** 250 entries
- **WHEN** staff request pages with `limit` `100` and follow `next_cursor` until it is null
- **THEN** they receive every entry exactly once, in order, over three pages.

#### Scenario: Entries written while staff page

- **WHEN** a new entry is stored after staff received the first page
- **THEN** the later pages neither skip nor repeat any entry that existed when paging began.

#### Scenario: Anonymous caller

- **WHEN** a caller without a valid token requests `GET /api/v1/admin/audit-entries`
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Passenger caller

- **WHEN** a caller with role `passenger` requests `GET /api/v1/admin/audit-entries`
- **THEN** core answers `403` with error code `FORBIDDEN`.

#### Scenario: Database unavailable

- **WHEN** core cannot reach its database while serving the audit read
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`.

### Requirement: Audit read filters

The audit read SHALL accept the optional filters `from` (inclusive) and `until` (exclusive). These are instants
with a time zone, and compare against `occurred_at` as UTC instants. The read SHALL also accept the optional filters
`entity_type`, `entity_id`, `actor_account_id`, `cursor` and `limit`, with `limit` from 1 to 500. All filters
SHALL combine. A malformed filter, or a `from` not before `until`, SHALL be rejected with `400 VALIDATION_ERROR`.

Implements: FR-HIS-02, FR-HIS-03

#### Scenario: History of one entity over a date range

- **GIVEN** a line created on `2026-12-01`, updated on `2026-12-03` and deactivated on `2026-12-05`
- **WHEN** staff request entries with `entity_type` `line`, that line's `entity_id`, `from`
  `2026-12-02T00:00:00Z` and `until` `2026-12-05T00:00:00Z`
- **THEN** core returns only the `updated` entry.

#### Scenario: Changes by one staff member

- **WHEN** staff request entries with `actor_account_id` `A`
- **THEN** core returns only entries whose actor is `A`, and no anonymised entry.

#### Scenario: Bounds given with an offset across a daylight-saving change

- **GIVEN** entries at `2026-10-25T00:30:00Z` and `2026-10-25T01:30:00Z`
- **WHEN** staff request entries with `from` `2026-10-25T01:00:00+00:00` and `until` `2026-10-25T03:00:00+01:00`
- **THEN** core returns only the entry at `2026-10-25T01:30:00Z`.

#### Scenario: Invalid filters

- **WHEN** staff send an unknown `entity_type`, a malformed `entity_id` or `actor_account_id`, an instant without
  a time zone, a cursor core did not issue, a `limit` outside 1 to 500, or a `from` at or after `until`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

### Requirement: Core keeps its operational history

Core SHALL never delete a trip, schedule, stop, line or disruption. It SHALL never change a trip, or the stops of
a trip, that has already passed, whether through a line edit, a schedule change or a disruption. Withdrawn
schedules, resolved and withdrawn disruptions, and deactivated stops and lines SHALL stay readable by id.

Implements: FR-HIS-01, NFR-DAT-03

#### Scenario: Withdrawing a schedule keeps its trips

- **GIVEN** a published schedule with a trip that ran yesterday and a trip tomorrow
- **WHEN** staff withdraw the schedule
- **THEN** `GET /api/v1/trips/{trip_id}` still returns both trips
- **AND** yesterday's trip is unchanged, with the same `status`, stop times and `updated_at`, and tomorrow's trip
  has status `withdrawn`.

#### Scenario: Line edit after a trip that runs past midnight has started

- **GIVEN** a trip on service day `2026-12-07` that leaves its first stop at local time `24:10`, and it is
  `2026-12-08T00:15:00Z`
- **WHEN** staff change the line's travel times
- **THEN** the trip keeps `service_day` `2026-12-07` and every stop's `scheduled_at` and `expected_at`
- **AND** a trip of the same line that has not started is recomputed.

#### Scenario: Schedule change after a trip across a daylight-saving change has started

- **GIVEN** a trip on service day `2026-10-25` that leaves at local time `00:50` (`2026-10-24T23:50:00Z`) and
  reaches its last stop after the clocks go back, and it is `2026-10-25T00:20:00Z`
- **WHEN** staff publish a higher-priority schedule for that line and day
- **THEN** the trip keeps its status and every stop's `scheduled_at` and `expected_at`.

#### Scenario: Disruption after a trip finished

- **GIVEN** a trip that reached its last stop at `2026-12-07T10:20:00Z`
- **WHEN** at `2026-12-07T11:00:00Z` staff register a line cancellation whose window starts at
  `2026-12-07T10:00:00Z`
- **THEN** the trip keeps its status, its stop times and its `updated_at`.

#### Scenario: Resolved and withdrawn disruptions stay readable

- **GIVEN** one disruption that was resolved and one that was withdrawn
- **WHEN** staff read each by id and list disruptions with status `resolved` or `withdrawn`
- **THEN** core returns both, with their full scope and the instant they closed.

#### Scenario: Deactivated stop and line stay readable

- **GIVEN** a deactivated stop and a deactivated line
- **WHEN** a client reads them with `GET /api/v1/stops/{stop_id}` and `GET /api/v1/lines/{line_id}`
- **THEN** core answers `200` with status `deactivated`
- **AND** the trips that ran on that line and called at that stop are still returned by
  `GET /api/v1/trips/{trip_id}`, unchanged.

### Requirement: Staff consult past activity over a date range in the web application

The web application SHALL let staff choose a period of Lisbon dates of at most 31 days and an optional line, and SHALL show for that period the trips by status from core, the disruptions whose window overlaps it from core, and the accepted and rejected validation totals from Ticketing. Each section SHALL load and fail on its own.
Implements: FR-HIS-02, FR-ACC-04, NFR-SEC-01, NFR-AVL-03, NFR-COM-05, NFR-DAT-03

#### Scenario: Staff consult a week of activity

- **WHEN** staff choose a line and the period `2026-12-01` to `2026-12-07`
- **THEN** core receives the trip read for those service days and the disruption read for the period's bounds in UTC, Ticketing receives the validation read for the same bounds, and the screen shows the trip counts by status, the disruptions and the validation totals

#### Scenario: The period includes a clock change

- **WHEN** staff choose the period `2026-10-25` to `2026-10-25`, the day Lisbon moves from UTC+1 to UTC+0
- **THEN** the disruption and validation reads use the bounds `2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z`, a day of 25 hours, and the trip read uses the service day `2026-10-25`

#### Scenario: Ticketing is down

- **WHEN** the validation read answers `503` twice
- **THEN** the validation section shows that the data could not be loaded, with a retry, and the trip and disruption sections stay shown

#### Scenario: The period breaks a rule

- **WHEN** the last day is before the first, or the period spans more than 31 days
- **THEN** the screen names the problem and sends nothing

#### Scenario: More trips than the screen reads

- **WHEN** core still has a `next_cursor` after five pages of trips
- **THEN** the screen says the counts cover the first 2500 trips

#### Scenario: A visitor opens past activity

- **WHEN** a visitor who is not signed in opens `/staff/activity`
- **THEN** the screen shows that a staff account is required, and no request is sent

### Requirement: Staff read the audit trail in the web application

The web application SHALL show staff core's audit trail newest first, in pages, filtered by a period of Lisbon dates sent as UTC bounds, an item type, an item id and a staff account id. Each entry SHALL show its Lisbon time, the change, the item, the acting account id or that the account was anonymised, and the full snapshot.
Implements: FR-HIS-03, FR-HIS-02, FR-ACC-04, NFR-SEC-01, NFR-SEC-06, NFR-DAT-03, NFR-COM-05, NFR-AVL-03, NFR-USA-03, NFR-USA-04

#### Scenario: Staff open the audit trail

- **WHEN** staff open `/staff/audit` on `2026-12-07`
- **THEN** core receives the audit read with `from` `2026-12-01T00:00:00Z`, `until` `2026-12-08T00:00:00Z` and `limit` `50`, and the screen lists the entries newest first
- **AND** an entry by the signed-in account is marked as theirs, and disruptions and schedules link to their staff page

#### Scenario: Staff load further pages

- **WHEN** the first page has a `next_cursor` and staff choose Load more
- **THEN** core receives the same filters with that cursor, the entries are appended in order, and Load more disappears once `next_cursor` is null

#### Scenario: Staff filter the trail

- **WHEN** staff choose an item type, an item id, their own account and a period, and apply
- **THEN** core receives `entity_type`, the lower-case `entity_id` and `actor_account_id`, and the period's UTC bounds, from the first page

#### Scenario: The period includes a clock change

- **WHEN** staff choose `2026-10-25` to `2026-10-25`, or `2026-03-29` to `2026-03-29`
- **THEN** core receives `2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z` (25 hours), or `2026-03-29T00:00:00Z` to `2026-03-29T23:00:00Z` (23 hours)

#### Scenario: The whole trail

- **WHEN** staff clear both dates and apply
- **THEN** core receives the read without `from` and `until`

#### Scenario: Anonymised actor

- **WHEN** an entry has `actor_account_id` null
- **THEN** the screen shows "Anonymised account" for it, never an empty or broken value, and still shows its snapshot

#### Scenario: Input breaks a rule

- **WHEN** an item or account id is not a UUID, the last day is before the first, or only one date is given
- **THEN** the screen names the problem and sends nothing

#### Scenario: Not staff

- **WHEN** a visitor or a passenger opens `/staff/audit`
- **THEN** the screen shows that a staff account is required, and no audit read is sent

#### Scenario: Core refuses the token

- **WHEN** the audit read answers `401`
- **THEN** the session ends and the access notice says it expired
- **AND** when it answers `403`, the access notice is shown

#### Scenario: Core is unavailable

- **WHEN** the audit read answers `503` after its retry
- **THEN** the screen says the data is temporarily unavailable, with the correlation id and a retry that loads the trail again

### Requirement: Staff account creation is recorded without personal data

Core SHALL write exactly one audit entry when staff create a staff account, in the same transaction as the account,
with `entity_type` `account`, the new account's id, action `created`, the acting staff account's id and the
request's correlation id. Unlike other entities, its snapshot SHALL hold only the account id, role and creation
instant, never the email or display name.

Implements: FR-HIS-03, NFR-SEC-01, NFR-SEC-06

#### Scenario: Staff account creation is recorded

- **GIVEN** staff account `A` is signed in
- **WHEN** `A` creates the staff account `B` with email `rui@example.org` and display name `Rui`
- **THEN** core stores one entry with `entity_type` `account`, `entity_id` `B`, action `created`,
  `actor_account_id` `A` and the request's correlation id
- **AND** its `snapshot` holds exactly `account_id` `B`, `role` `staff` and `created_at`
- **AND** the audit read of that entry contains neither `rui@example.org` nor `Rui`.

#### Scenario: A rejected account creation records nothing

- **WHEN** staff try to create an account whose email is taken, or send an invalid body, or a passenger tries to
  create one
- **THEN** core stores no audit entry.

#### Scenario: Audit write fails during account creation

- **WHEN** writing the audit entry fails while staff create an account
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no account was created, so the same request can be sent again.

### Requirement: Audit read filters by account entries

The audit read SHALL accept `account` as a value of the `entity_type` filter, in addition to `stop`, `line`,
`schedule`, `trip` and `disruption`, and SHALL then return only entries of account creations.

Implements: FR-HIS-02, FR-HIS-03

#### Scenario: Staff accounts created by others

- **GIVEN** staff account `A` created a stop and the staff account `B`
- **WHEN** staff request `GET /api/v1/admin/audit-entries` with `entity_type` `account`
- **THEN** core answers `200` with only the entry for `B`, with action `created`.

#### Scenario: Passenger filters account entries

- **WHEN** a caller with role `passenger` requests audit entries with `entity_type` `account`
- **THEN** core answers `403` with error code `FORBIDDEN`.
