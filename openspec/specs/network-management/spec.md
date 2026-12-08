# network-management Specification

## Purpose
Lets staff build and maintain the bus network (stops, lines with their ordered stop sequence and the travel time
to each stop), keeps network data consistent, keeps past trips referring to the stops they served and the line code they ran under, and records
every network change as an event for passengers' notifications.

## Requirements

### Requirement: Staff create stops

Core SHALL let staff create a stop from a name, a latitude and a longitude. Core SHALL trim the name, reject a
blank name or missing coordinates, create the stop as `active` and answer with its full snapshot.

Implements: FR-NET-01, FR-NET-05, NFR-SEC-01

#### Scenario: Staff create a stop

- **WHEN** staff send `POST /api/v1/admin/stops` with name `  Praça do Comércio `, latitude `38.707751` and
  longitude `-9.136592`
- **THEN** core answers `201` with a new stop id, name `Praça do Comércio`, the coordinates, status `active` and
  `updated_at`
- **AND** the body validates against the Stop schema.

#### Scenario: Blank name or missing coordinates

- **WHEN** staff create a stop with name `"   "`, or without `latitude`, or with `longitude` `null`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no stop is created and no event is written.

#### Scenario: Passenger or anonymous caller

- **WHEN** a passenger token or no token is sent to `POST /api/v1/admin/stops`
- **THEN** core answers `403 FORBIDDEN` for the passenger and `401 AUTHENTICATION_REQUIRED` without a token
- **AND** no stop is created.

#### Scenario: Database down while creating a stop

- **WHEN** core's database is unreachable while staff create a stop
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** afterwards neither the stop nor its event exists.

### Requirement: Staff update active stops

Core SHALL let staff change the name or coordinates of an active stop, with the same rules as creation. An update
of a deactivated stop SHALL be rejected with `422 STOP_NOT_ACTIVE`, and an unknown stop with `404 STOP_NOT_FOUND`.
A stop's name and coordinates describe the same place: past trips, tickets and validations refer to the stop by
id and show its current values.

Implements: FR-NET-01, FR-NET-05, FR-NET-07, NFR-SEC-01

#### Scenario: Rename a stop

- **WHEN** staff send `PATCH /api/v1/admin/stops/{stop_id}` with name `Cais do Sodré` for an active stop
- **THEN** core answers `200` with the new name, the unchanged coordinates and a later `updated_at`
- **AND** the stop id, and the stop times of existing trips at that stop, are unchanged.

#### Scenario: Deactivated or unknown stop

- **WHEN** staff update a deactivated stop, or a stop id that does not exist
- **THEN** core answers `422 STOP_NOT_ACTIVE` for the deactivated stop and `404 STOP_NOT_FOUND` for the unknown id
- **AND** nothing is changed and no event is written.

#### Scenario: Invalid update

- **WHEN** staff send an empty body, an unknown field, a blank name or `latitude` `null`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Passenger updates a stop

- **WHEN** a passenger sends `PATCH /api/v1/admin/stops/{stop_id}`
- **THEN** core answers `403 FORBIDDEN` and the stop is unchanged.

### Requirement: Stop deactivation is permanent and repeatable

Core SHALL let staff deactivate a stop that is not in use. A deactivated stop SHALL never be reactivated or
deleted. Deactivating an already deactivated stop SHALL answer `200` with its current snapshot and change nothing.

Implements: FR-NET-01, FR-NET-07, NFR-SEC-01

#### Scenario: Deactivate an unused stop

- **WHEN** staff send `POST /api/v1/admin/stops/{stop_id}/deactivation` for an active stop that is not in use
- **THEN** core answers `200` with status `deactivated`
- **AND** the stop still exists, and past trips still refer to it.

#### Scenario: Repeated deactivation

- **WHEN** staff deactivate the same stop a second time
- **THEN** core answers `200` with the same snapshot, including the same `updated_at`
- **AND** no second event is written.

#### Scenario: Passenger or anonymous caller deactivates a stop

- **WHEN** a passenger token or no token is sent to the stop deactivation endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED`
- **AND** the stop stays active.

### Requirement: A stop in use cannot be deactivated

Core SHALL reject the deactivation of a stop with `422 STOP_IN_USE` while an active line's sequence contains it, a
`scheduled` trip has a stop time at it or naming it as alternative stop with expected time at or after now, or an
unresolved, unwithdrawn disruption not yet ended names it as alternative stop.

Implements: FR-NET-01, FR-NET-05, NFR-DAT-03

#### Scenario: Stop on an active line

- **WHEN** staff deactivate a stop that is in the sequence of an active line
- **THEN** core answers `422` with error code `STOP_IN_USE`
- **AND** the stop stays active.

#### Scenario: Stop only on a deactivated line

- **WHEN** staff deactivate a stop whose only line is deactivated and which no trip or disruption still uses
- **THEN** core answers `200` with status `deactivated`.

#### Scenario: Trip still to serve the stop after midnight

- **WHEN** at `2026-12-07T23:50Z` staff deactivate a stop served by a `scheduled` trip of service day `2026-12-07`
  at local time `24:35` (expected at `2026-12-08T00:35Z`)
- **THEN** core answers `422` with error code `STOP_IN_USE`.

#### Scenario: Trips that already passed the stop

- **WHEN** staff deactivate a stop whose only trips are `scheduled` trips whose expected time at the stop is
  before now, or `cancelled` or `withdrawn` trips
- **THEN** the trips do not keep the stop in use.

#### Scenario: Expected time across a daylight-saving change

- **WHEN** at `2026-10-25T03:00Z` staff deactivate a stop served by a `scheduled` trip at local time `03:30` on
  service day `2026-10-25`, after Lisbon left summer time that night (expected at `2026-10-25T03:30Z`)
- **THEN** core answers `422` with error code `STOP_IN_USE`, because the comparison uses the stored UTC instant and
  not the local time with a summer-time offset.

#### Scenario: Alternative stop of a diversion

- **WHEN** staff deactivate a stop that a planned diversion without trips yet names as alternative stop, or that a
  future trip stop time names as `alternative_stop_id`
- **THEN** core answers `422` with error code `STOP_IN_USE`.

#### Scenario: Alternative stop of a closed diversion

- **WHEN** the only diversion naming the stop as alternative stop is resolved, withdrawn, or ended before now
- **THEN** the diversion does not keep the stop in use.

### Requirement: Staff create lines with a stop sequence and travel times

Core SHALL let staff create a line from a code, a name and an ordered list of at least two stops, each given as a
stop id and `travel_minutes`, the minutes from the line's first stop, numbering the sequence from 1. Core SHALL
trim code and name, reject blank values, and store the code as entered. The line is created `active`.

Implements: FR-NET-02, FR-NET-05, NFR-SEC-01

#### Scenario: Staff create a line

- **WHEN** staff send `POST /api/v1/admin/lines` with code ` 15E `, name `Praça do Comércio - Algés` and three
  active stops with `travel_minutes` `0`, `4` and `9`
- **THEN** core answers `201` with code `15E`, status `active` and stops with sequence `1`, `2`, `3` and
  `travel_minutes` `0`, `4`, `9` in the order sent
- **AND** the body validates against the Line schema.

#### Scenario: Invalid line input

- **WHEN** staff create a line with a blank code, a blank name, one stop, a stop without `travel_minutes`, or a
  stop id that is not a UUID
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no line is created.

#### Scenario: Passenger creates a line

- **WHEN** a passenger sends `POST /api/v1/admin/lines`
- **THEN** core answers `403 FORBIDDEN` and no line is created.

#### Scenario: Database down while creating a line

- **WHEN** core's database is unreachable while staff create a line
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** afterwards neither the line, its sequence nor its event exists.

### Requirement: Line codes are unique regardless of case

Core SHALL reject a line code that another line already uses in any letter case, deactivated lines included, with
`409 LINE_CODE_TAKEN`. The rule SHALL hold for concurrent requests.

Implements: FR-NET-02, FR-NET-05, NFR-ARC-04

#### Scenario: Same code in another case

- **WHEN** staff create a line `15e` while line `15E` exists
- **THEN** core answers `409` with error code `LINE_CODE_TAKEN`
- **AND** no line is created.

#### Scenario: Concurrent creation of one code

- **WHEN** two staff requests create lines `7` and `7` at the same time
- **THEN** exactly one answers `201` and the other answers `409 LINE_CODE_TAKEN`, or `409 CONCURRENT_CHANGE` if
  the first holds its insert longer than the lock timeout
- **AND** exactly one line with that code and one event exist.

### Requirement: Stop sequences are consistent

Core SHALL reject a stop sequence that names the same stop twice in a row with `400 VALIDATION_ERROR`, and one that
names a stop that does not exist or is deactivated with `422 STOP_NOT_ACTIVE`. Non-adjacent repeats SHALL be
accepted.

Implements: FR-NET-02, FR-NET-05

#### Scenario: Stop repeated in a row

- **WHEN** staff create or update a line with stops `A, B, B, C`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Circular and out-and-back lines

- **WHEN** staff create a line with stops `A, B, C, A`, and another with `A, B, C, B, D`
- **THEN** core answers `201` for both, with every stop at its own sequence number and travel time.

#### Scenario: Unknown or deactivated stop

- **WHEN** staff create or update a line whose stops include a deactivated stop or an id that names no stop
- **THEN** core answers `422` with error code `STOP_NOT_ACTIVE`
- **AND** the line and its sequence are unchanged.

### Requirement: Travel times are consistent

Core SHALL reject with `400 VALIDATION_ERROR` a `travel_minutes` that is not an integer or is above `1440` (24
hours), a first stop whose
`travel_minutes` is not `0`, and a later stop whose `travel_minutes` is below the previous stop's. Equal travel
times of consecutive stops SHALL be accepted.

Implements: FR-NET-02, FR-NET-05

#### Scenario: Invalid travel times

- **WHEN** staff create or update a line with `travel_minutes` `2, 5, 9` (first not `0`), `0, 5, 3` (decreasing),
  `0, 2.5, 6`, `0, "4", 6` or `0, true, 6` (not an integer)
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no line is created, or the line and its sequence are unchanged.

#### Scenario: Travel time above 24 hours

- **WHEN** staff create or update a line with `travel_minutes` `0, 30, 1441`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no line is created, or the line and its sequence are unchanged.

#### Scenario: Travel time of exactly 24 hours

- **WHEN** staff create a line with `travel_minutes` `0, 30, 1440`
- **THEN** core answers `201` with those travel times.

#### Scenario: Two stops in the same minute

- **WHEN** staff create a line with `travel_minutes` `0, 3, 3, 7`
- **THEN** core answers `201` with those travel times.

### Requirement: Staff update active lines

Core SHALL let staff change the name or stops (sequence and travel times) of an active line, with the rules of
creation. A line's code SHALL be fixed at creation: an update naming `code` SHALL be rejected with
`400 VALIDATION_ERROR` and change nothing. An update of a deactivated line SHALL be rejected with
`422 LINE_NOT_ACTIVE`, and an unknown line with `404 LINE_NOT_FOUND`.

Implements: FR-NET-02, FR-NET-05, FR-NET-07, NFR-SEC-01

#### Scenario: Rename a line

- **WHEN** staff send `PATCH /api/v1/admin/lines/{line_id}` with name `Praça do Comércio - Belém`
- **THEN** core answers `200` with the new name, the same code and sequence, and a later `updated_at`.

#### Scenario: Change a line's code

- **WHEN** staff send `PATCH /api/v1/admin/lines/{line_id}` with code `15F` for line `15E`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** the line keeps code `15E`, so its past trips, tickets and validations still show `15E`, and no event is
  written.

#### Scenario: Replace the stop sequence

- **WHEN** staff update a line's `stops` from `A 0, B 4, C 9` to `A 0, D 5, C 9` (stop and `travel_minutes`)
- **THEN** core answers `200` with stops `A`, `D`, `C` at sequence `1`, `2`, `3` with `travel_minutes` `0`, `5`,
  `9`.

#### Scenario: Change only travel times

- **WHEN** staff update a line's `stops` from `A 0, B 4, C 9` to `A 0, B 6, C 11`
- **THEN** core answers `200` with the new travel times, the same stops and a later `updated_at`
- **AND** the outbox holds exactly one `core.line.updated` event for it.

#### Scenario: Deactivated or unknown line

- **WHEN** staff update a deactivated line, or a line id that does not exist
- **THEN** core answers `422 LINE_NOT_ACTIVE` for the deactivated line and `404 LINE_NOT_FOUND` for the unknown id
- **AND** nothing is changed and no event is written.

#### Scenario: Passenger updates a line

- **WHEN** a passenger sends `PATCH /api/v1/admin/lines/{line_id}`
- **THEN** core answers `403 FORBIDDEN` and the line is unchanged.

### Requirement: Line deactivation is permanent and refused while trips remain

Core SHALL let staff deactivate a line, permanently, and SHALL reject it with `422 LINE_IN_USE` while one of its
`scheduled` trips has a stop time expected at or after now. Deactivating a deactivated line SHALL answer `200` with
its current snapshot and change nothing.

Implements: FR-NET-02, FR-NET-05, FR-NET-07, NFR-DAT-03, NFR-SEC-01

#### Scenario: Deactivate a line without remaining trips

- **WHEN** staff send `POST /api/v1/admin/lines/{line_id}/deactivation` for a line whose trips have all run or
  were cancelled or withdrawn
- **THEN** core answers `200` with status `deactivated`
- **AND** its sequence, schedules and past trips are kept.

#### Scenario: Line with trips still to run

- **WHEN** staff deactivate a line that has a `scheduled` trip expected at a stop later today
- **THEN** core answers `422` with error code `LINE_IN_USE`
- **AND** the line stays active and no schedule or trip is changed.

#### Scenario: Trip of yesterday's service day still running

- **WHEN** at `2026-12-08T00:10Z` staff deactivate a line whose `scheduled` trip of service day `2026-12-07` is
  expected at its last stop at local time `24:35`
- **THEN** core answers `422` with error code `LINE_IN_USE`.

#### Scenario: Repeated line deactivation

- **WHEN** staff deactivate an already deactivated line
- **THEN** core answers `200` with the same snapshot, including the same `updated_at`, and no event is written.

#### Scenario: Passenger deactivates a line

- **WHEN** a passenger token or no token is sent to the line deactivation endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED` and the line stays active.

### Requirement: No active line holds a deactivated stop

Core SHALL keep every stop in the sequence of an active line active, also when a stop deactivation and a line
create or update that names the stop run at the same time.

Implements: FR-NET-05, NFR-REL-03

#### Scenario: Stop deactivation races a line update

- **WHEN** staff deactivate stop `D` while, at the same time, other staff update a line to the sequence `A, D, C`
- **THEN** exactly one request succeeds: either the line holds `D` and the deactivation answers
  `422 STOP_IN_USE`, or `D` is deactivated and the line update answers `422 STOP_NOT_ACTIVE`
- **AND** afterwards no active line's sequence contains a deactivated stop.

#### Scenario: Two edits of one line at the same time

- **WHEN** two staff update the same line at the same time
- **THEN** both answer `200`, the line holds the values of the request that committed last, and each committed
  update has its own event.

### Requirement: A lock wait that runs out is a conflict

Core SHALL answer `409 CONCURRENT_CHANGE` and change nothing when a network write waits longer than its lock
timeout for a row that another network write holds. A statement that times out for any other reason SHALL answer
`503 DEPENDENCY_UNAVAILABLE`.

Implements: NFR-REL-03, FR-NET-05

#### Scenario: Stop held by another write past the lock timeout

- **WHEN** staff deactivate stop `D` while another transaction holds a lock on `D` for longer than the lock timeout
- **THEN** core answers `409` with error code `CONCURRENT_CHANGE`
- **AND** `D` stays active and no event is written.

#### Scenario: Slow statement without a lock wait

- **WHEN** a network write's statement runs past core's statement timeout without waiting for a lock
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE` and nothing is changed.

### Requirement: Staff list all stops and lines

Core SHALL let staff list every stop, ordered by name, at `GET /api/v1/admin/stops` and every line, ordered by code,
at `GET /api/v1/admin/lines`, deactivated ones included, with an optional `status` filter of `active` or
`deactivated`.

Implements: FR-NET-01, FR-NET-02, NFR-SEC-01

#### Scenario: Staff list stops with deactivated ones

- **WHEN** staff list stops without a filter while one of three stops is deactivated
- **THEN** core answers `200` with all three stops ordered by name, each validating against the Stop schema.

#### Scenario: Filter by status

- **WHEN** staff list lines with `status=deactivated`
- **THEN** core answers `200` with only the deactivated lines, ordered by code.

#### Scenario: Invalid filter

- **WHEN** staff list stops with `status=closed`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Passenger lists admin data

- **WHEN** a passenger token or no token is sent to either staff list
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED`.

### Requirement: Each network change writes one event

Core SHALL write exactly one event per committed stop or line creation, change or deactivation, of type
`core.stop.created`, `.updated`, `.deactivated` or `core.line.created`, `.updated`, `.deactivated`, carrying the full
snapshot after the change, in the change's transaction. Requests that change nothing SHALL write none.

Implements: FR-NET-06, NFR-REL-02

#### Scenario: Line created

- **WHEN** staff create a line
- **THEN** the outbox holds one `core.line.created` event with `event_version` 2 whose `data` equals the response
  body and which validates against the `core.line.created` v2 schema, with the request's correlation id.

#### Scenario: Update that changes nothing

- **WHEN** staff send an update whose trimmed values equal the stop's or line's current values, for a line its
  stops with their travel times included
- **THEN** core answers `200` with the current snapshot and unchanged `updated_at`
- **AND** no event is written.

#### Scenario: Outbox write fails

- **WHEN** writing the event fails while staff deactivate a stop
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** the stop is still active and no event exists.

#### Scenario: Broker down

- **WHEN** the message broker is unreachable while staff create a stop
- **THEN** core answers `201` and the event waits in the outbox.

### Requirement: Network data rules hold in the database

Core's database SHALL itself reject line codes that differ from another line's code only in case, stop and line
names or line codes with surrounding spaces, stops without latitude or longitude, and line stops without a travel
time or with one below `0` or above `1440`, whoever writes them. Rolling back the network migration of this change SHALL never
discard travel times.

Implements: FR-NET-05, NFR-ARC-04

#### Scenario: Direct write bypassing the service

- **WHEN** a statement inserts line `15e` while `15E` exists, a stop named `" Rossio"`, a stop with a `NULL`
  latitude, or a line stop with `travel_minutes` `NULL`, `-1` or `1441`
- **THEN** the database rejects the statement and stores nothing.

#### Scenario: Migration rolled back

- **WHEN** the network migration of this change is rolled back and applied again on a database holding valid
  stops and no line stops
- **THEN** both steps succeed and the stops are unchanged.

#### Scenario: Rollback refused while lines have stops

- **WHEN** the network migration's rollback runs on a database where a line has a stop sequence
- **THEN** the rollback fails and changes nothing
- **AND** the migration stays applied and the travel times are kept.
