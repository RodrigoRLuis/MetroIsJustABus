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

### Requirement: Staff create draft schedules

Core SHALL let staff create a draft schedule for an active line from a name, days of the week, a window of at
most 366 service days, a priority and at least one template trip. Each template trip is a departure from `00:00`
to `23:59` and a capacity of at least 1. Core SHALL trim the name and answer with the schedule and its template
trips.

Implements: FR-NET-03, FR-NET-04, FR-OCC-01, NFR-SEC-01

#### Scenario: Staff create a draft

- **WHEN** staff send `POST /api/v1/admin/schedules` for an active line with name `Line 15E weekdays`, days
  `[1, 2, 3, 4, 5]`, window `2026-12-07` to `2026-12-18`, priority `0` and trips `{departure: "07:15", capacity:
  80}` and `{departure: "23:30", capacity: 40}`
- **THEN** core answers `201` with status `draft`, the two template trips with their departures and capacities,
  and no trip is generated
- **AND** the body validates against the ScheduleDetail schema and no event is written.

#### Scenario: A schedule for a whole year

- **WHEN** staff create a schedule with window `2027-01-01` to `2027-12-31`
- **THEN** core answers `201` with status `draft`.

#### Scenario: Two template trips with the same departure

- **WHEN** staff create a schedule with two trips that both depart at `08:00`, with capacities `80` and `60`
- **THEN** core answers `201` with both template trips, each with its own `schedule_trip_id`.

#### Scenario: Malformed schedule

- **WHEN** staff create a schedule with a blank name, no trips, a departure `24:00` or `7:15`, a capacity `0`,
  days `[0]` or `[1, 1]`, a field the contract does not define, or a line id that is not a UUID
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no schedule is created.

#### Scenario: Window breaks the schedule rules

- **WHEN** staff create a schedule whose `valid_to` is before its `valid_from`, or whose window spans more than 366
  service days
- **THEN** core answers `422` with error code `INVALID_SCHEDULE`
- **AND** no schedule is created.

#### Scenario: Unknown or deactivated line

- **WHEN** staff create a schedule for a line id that names no line, or for a deactivated line
- **THEN** core answers `404 LINE_NOT_FOUND` for the unknown id and `422 LINE_NOT_ACTIVE` for the deactivated
  line.

#### Scenario: Passenger or anonymous caller creates a schedule

- **WHEN** a passenger token or no token is sent to `POST /api/v1/admin/schedules`
- **THEN** core answers `403 FORBIDDEN` for the passenger and `401 AUTHENTICATION_REQUIRED` without a token
- **AND** no schedule is created.

#### Scenario: Database down while creating a schedule

- **WHEN** core's database is unreachable while staff create a schedule
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** afterwards neither the schedule nor its template trips exist.

### Requirement: Staff read and list schedules

Core SHALL let staff list schedules of every status, optionally for one line, and read one schedule with its
template trips. Each template trip SHALL show its stop times computed from its departure and the line's current
stops and travel times.

Implements: FR-NET-03, FR-NET-04, NFR-SEC-01

#### Scenario: Read a schedule with computed stop times

- **GIVEN** line `15E` with stops `A`, `B`, `C` at `travel_minutes` `0`, `40`, `75`
- **WHEN** staff read a schedule of that line with a trip departing at `07:15`
- **THEN** core answers `200`, and that template trip has stop times `A 07:15`, `B 07:55`, `C 08:30`, each with
  its `sequence` and `stop_id`.

#### Scenario: Template trip shown after a line edit

- **WHEN** staff change the travel time of `B` to `45` and read the schedule again
- **THEN** the template trip shows `B` at `08:00`.

#### Scenario: List schedules of a line

- **WHEN** staff send `GET /api/v1/admin/schedules?line_id=<line>` while the line has a draft, a published and a
  withdrawn schedule
- **THEN** core answers `200` with all three summaries and no schedule of another line.

#### Scenario: Unknown schedule

- **WHEN** staff read a schedule id that names no schedule
- **THEN** core answers `404` with error code `SCHEDULE_NOT_FOUND`.

#### Scenario: Passenger reads staff schedules

- **WHEN** a passenger token or no token is sent to either schedule read endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED`.

### Requirement: Trip stop times are departure plus travel time

Core SHALL compute each stop time of a trip as its departure plus the stop's `travel_minutes`, as a local time of
the service day from `00:00` to `47:59`, and its `scheduled_at` in `Europe/Lisbon`. A local time that does not
exist SHALL map to the instant the clocks change. A local time that occurs twice SHALL map to its first
occurrence. `expected_at` SHALL start equal to `scheduled_at`.

Implements: FR-NET-03, NFR-DAT-03

#### Scenario: Trip running past midnight

- **WHEN** a trip of service day `2026-12-18` departs at `23:30` on a line with `travel_minutes` `0`, `40`, `75`
- **THEN** its stops have local times `23:30`, `24:10`, `24:45`
- **AND** `scheduled_at` `2026-12-18T23:30:00Z`, `2026-12-19T00:10:00Z` and `2026-12-19T00:45:00Z`.

#### Scenario: Clocks go forward in Lisbon

- **WHEN** a trip of service day `2027-03-28` departs at `00:30` on a line with `travel_minutes` `0`, `45`, `120`
- **THEN** its stops have local times `00:30`, `01:15`, `02:30`
- **AND** `scheduled_at` `2027-03-28T00:30:00Z`, `2027-03-28T01:00:00Z` (`01:15` does not exist that night) and
  `2027-03-28T01:30:00Z`.

#### Scenario: Clocks go back in Lisbon

- **WHEN** a trip of service day `2026-10-25` departs at `00:50` on a line with `travel_minutes` `0`, `40`, `80`
- **THEN** its stops have `scheduled_at` `2026-10-24T23:50:00Z`, `2026-10-25T00:30:00Z` (first occurrence of
  `01:30`) and `2026-10-25T02:10:00Z`
- **AND** `scheduled_at` never decreases along the stops.

### Requirement: Publishing a schedule generates its trips

Core SHALL, on publication, generate one `scheduled` trip for each template trip on each day of the window that
the schedule wins, with a random `trip_id`, the template's capacity and computed stop times. Core SHALL not
generate trips for days before today in Lisbon, nor for runs that departed before now, nor for days after the
last day of the rolling window; those days are generated when the window reaches them.

Implements: FR-NET-03, FR-NET-04, FR-OCC-01, NFR-DAT-03

#### Scenario: Staff publish a schedule

- **GIVEN** at `2026-12-07T10:00:00Z` a draft for Monday to Friday from `2026-12-07` to `2026-12-18` with trips
  departing at `07:15` and `23:30`, and no other schedule on the line
- **WHEN** staff send `POST /api/v1/admin/schedules/{schedule_id}/publication`
- **THEN** core answers `200` with status `published`
- **AND** the line has 9 new `scheduled` trips: `23:30` on each of the 5 weekdays from `2026-12-07` to
  `2026-12-11`, and `07:15` on the 4 weekdays after today, because today's `07:15` run has already departed
- **AND** no trip exists for `2026-12-14` to `2026-12-18`, which lie after the window ending on `2026-12-13`.

#### Scenario: Window that started in the past

- **WHEN** at `2026-12-07T10:00:00Z` staff publish a draft whose window runs from `2026-12-01` to `2026-12-18`
- **THEN** core generates no trip for service days before `2026-12-07`.

#### Scenario: Window entirely in the past

- **WHEN** at `2026-12-07T10:00:00Z` staff publish a draft whose window ends on `2026-12-06`
- **THEN** core answers `422` with error code `INVALID_SCHEDULE`
- **AND** the schedule stays a draft and no trip or event is written.

#### Scenario: Schedule starting after the window

- **WHEN** at `2026-12-07T10:00:00Z` staff publish a draft whose window runs from `2027-01-04` to `2027-01-29`
- **THEN** core answers `200` with status `published`, and no trip is generated until `2027-01-04` enters the
  rolling window.

#### Scenario: Trip generated across a daylight-saving change

- **GIVEN** a published schedule for Sundays that includes `2027-03-28` and `2027-04-04`, with a trip departing at
  `00:30` on a line with `travel_minutes` `0`, `45`, `120`
- **WHEN** the trips of `2027-03-28` and of `2027-04-04` are generated, at publication or when each day enters
  the window
- **THEN** the trip of `2027-03-28` has `scheduled_at` `2027-03-28T00:30:00Z`, `2027-03-28T01:00:00Z` and
  `2027-03-28T01:30:00Z`
- **AND** the trip of the following Sunday `2027-04-04` has `scheduled_at` `2027-04-03T23:30:00Z`,
  `2027-04-04T00:15:00Z` and `2027-04-04T01:30:00Z`.

#### Scenario: Passenger publishes a schedule

- **WHEN** a passenger token or no token is sent to the publication endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED`
- **AND** the schedule stays a draft and no trip is generated.

### Requirement: Schedule publication follows the schedule lifecycle

Core SHALL publish only a draft of an active line. Repeating the publication of a published schedule SHALL answer
`200` with its current state and change nothing. Publishing a withdrawn schedule SHALL answer `422
SCHEDULE_STATE_INVALID`, for a deactivated line `422 LINE_NOT_ACTIVE`, and an overlap with a published schedule
of the same priority `409 SCHEDULE_CONFLICT`.

Implements: FR-NET-04, FR-NET-05, NFR-COM-06

#### Scenario: Repeated publication

- **WHEN** staff publish an already published schedule
- **THEN** core answers `200` with the same summary, including the same `updated_at`
- **AND** no trip and no event is written.

#### Scenario: Publishing a withdrawn schedule

- **WHEN** staff publish a withdrawn schedule
- **THEN** core answers `422` with error code `SCHEDULE_STATE_INVALID` and nothing changes.

#### Scenario: Repeated publication after the line was deactivated

- **WHEN** staff publish again a published schedule whose line has since been deactivated
- **THEN** core answers `200` with the same summary, including the same `updated_at`
- **AND** no trip and no event is written.

#### Scenario: Line deactivated after the draft was created

- **WHEN** staff publish a draft whose line has been deactivated
- **THEN** core answers `422` with error code `LINE_NOT_ACTIVE`
- **AND** the schedule stays a draft and no trip is generated.

#### Scenario: Same priority on a shared day

- **GIVEN** a published schedule of a line with priority `0` for Monday to Friday
- **WHEN** staff publish another schedule of that line with priority `0` that includes a shared Friday
- **THEN** core answers `409` with error code `SCHEDULE_CONFLICT`
- **AND** the second schedule stays a draft and no trip or event is written.

### Requirement: The highest-priority schedule applies on each day

Core SHALL keep, on each service day of a line, only the trips of the published schedule with the highest
priority that covers that day. When a publication or withdrawal changes the winner of a day, core SHALL withdraw
the other schedules' trips that have not started, reinstate the winner's withdrawn trips that have not started,
and generate its missing ones, on the days of the rolling window.

Implements: FR-NET-04, FR-NET-05, FR-NET-07

#### Scenario: A holiday schedule overrides the base schedule

- **GIVEN** a published base schedule of priority `0` for Monday to Friday whose trips exist on `2026-12-24`
- **WHEN** staff publish a schedule of priority `1` for Thursday `2026-12-24` only
- **THEN** the base schedule's trips of `2026-12-24` become `withdrawn`, keeping their rows and `trip_id`
- **AND** the holiday schedule's trips of `2026-12-24` are generated, and the base trips of other days are
  unchanged.

#### Scenario: Stacked overrides are withdrawn one by one

- **GIVEN** published schedules of priority `0`, `1` and `2` that all cover `2026-12-24`, so that only the
  priority-`2` trips of that day are `scheduled`
- **WHEN** staff withdraw the priority-`2` schedule
- **THEN** the priority-`1` trips of `2026-12-24` are reinstated with their original `trip_id`
- **AND** the priority-`0` trips of that day stay `withdrawn`.

#### Scenario: Trips that have started are kept

- **WHEN** an override of today is published at `2026-12-24T12:00:00Z` while a base trip of today has departed
  and is still running
- **THEN** that base trip stays `scheduled`
- **AND** only the base trips of today that have not started are withdrawn.

#### Scenario: Concurrent publications on one line

- **WHEN** staff publish schedules of priority `0` and `1` of the same line, sharing a day, at the same time
- **THEN** both answer `200`
- **AND** afterwards every shared day has `scheduled` trips of the priority-`1` schedule only.

#### Scenario: Override of a day after the window

- **GIVEN** a published base schedule covering `2027-01-20`, while the window ends on `2026-12-16`
- **WHEN** staff publish a schedule of priority `1` for `2027-01-20` only
- **THEN** core answers `200`, and no trip of `2027-01-20` is generated or changed
- **AND** when `2027-01-20` enters the window, only the override's trips of that day are `scheduled`.

### Requirement: Staff withdraw schedules

Core SHALL let staff withdraw a schedule. Withdrawing a published schedule SHALL withdraw its trips that have not
started and reconcile its days within the rolling window; later days have no trips to withdraw.
Withdrawing a draft SHALL discard it without any event. A withdrawn schedule SHALL never be published again.
Repeating a withdrawal SHALL answer `200` with its current state and change nothing.

Implements: FR-NET-04, FR-NET-07, NFR-COM-06, NFR-SEC-01

#### Scenario: Withdraw a published schedule

- **WHEN** staff send `POST /api/v1/admin/schedules/{schedule_id}/withdrawal` for a published schedule with trips
  that have run, one trip running and trips still to come
- **THEN** core answers `200` with status `withdrawn`
- **AND** the trips still to come within the window become `withdrawn`, and the trips that ran or are running are
  unchanged.

#### Scenario: Withdraw a draft

- **WHEN** staff withdraw a draft
- **THEN** core answers `200` with status `withdrawn`
- **AND** no trip changes and no event is written.

#### Scenario: Repeated withdrawal

- **WHEN** staff withdraw an already withdrawn schedule
- **THEN** core answers `200` with the same summary, including the same `updated_at`, and no event is written.

#### Scenario: Unknown schedule

- **WHEN** staff withdraw a schedule id that names no schedule
- **THEN** core answers `404` with error code `SCHEDULE_NOT_FOUND`.

#### Scenario: Passenger withdraws a schedule

- **WHEN** a passenger token or no token is sent to the withdrawal endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED` and the schedule is unchanged.

### Requirement: Reinstated trips follow the current line

Core SHALL recompute the stop times of a withdrawn trip from its departure and the line's current stops and
travel times when it reinstates the trip, keeping its `trip_id` and capacity, and SHALL apply the disruptions that cover it.

Implements: FR-NET-03, FR-NET-07, FR-DIS-04, FR-DIS-05

#### Scenario: Line edited while a trip was withdrawn

- **GIVEN** a base trip of `2026-12-24` withdrawn by a holiday override, after which staff added stop `D` to the
  line
- **WHEN** staff withdraw the holiday override
- **THEN** the base trip is `scheduled` again with the same `trip_id` and capacity, and serves `D` at the time the
  line's travel times give.

#### Scenario: Reinstated trip inside a diversion

- **GIVEN** a base trip withdrawn by a holiday override, and a diversion registered meanwhile that covers it
- **WHEN** staff withdraw the holiday override
- **THEN** the base trip is `scheduled` again with the diversion's stops `not_served`.

### Requirement: A line edit recomputes the trips that have not started

Core SHALL, when staff change a line's stops or travel times, recompute in the same transaction every `scheduled`
trip of the line whose first stop's `expected_at` is after now, keeping its `trip_id` and capacity. Trips that
have started or ended, and withdrawn or cancelled trips, SHALL be unchanged. Each recomputed trip SHALL keep the
effects of the disruptions that cover it.

Implements: FR-NET-03, FR-NET-07, NFR-DAT-03, FR-DIS-03, FR-DIS-05

#### Scenario: Stop added to a line

- **GIVEN** at `2026-12-07T10:00:00Z` line `15E` with stops `A 0`, `B 40`, `C 75` and trips departing at
  `09:30` (running) and at `23:30` today
- **WHEN** staff update the line's stops to `A 0`, `D 20`, `B 45`, `C 80`
- **THEN** the `23:30` trip has stops `A 23:30`, `D 23:50`, `B 24:15`, `C 24:50` with the same `trip_id` and
  capacity
- **AND** the `09:30` trip keeps stops `A`, `B`, `C` and their times.

#### Scenario: Overridden capacity survives a recompute

- **WHEN** staff override a trip's capacity to `100` and then change the line's travel times
- **THEN** the recomputed trip still has capacity `100`.

#### Scenario: Rename only

- **WHEN** staff change only a line's name
- **THEN** no trip is recomputed and no trip event is written.

#### Scenario: Recompute across a daylight-saving change

- **GIVEN** at `2027-03-27T22:00:00Z` a trip of service day `2027-03-27` departing at `23:30` on a line with
  `travel_minutes` `0`, `45`, `120`
- **WHEN** staff change the travel times to `0`, `20`, `90`
- **THEN** the trip's stops have local times `23:30`, `23:50`, `25:00`
- **AND** `scheduled_at` `2027-03-27T23:30:00Z`, `2027-03-27T23:50:00Z` and `2027-03-28T01:00:00Z`, because
  `01:00` does not exist in Lisbon that night.

#### Scenario: Delayed first stop not yet reached

- **WHEN** a trip scheduled at its first stop before now has an `expected_at` there after now, and staff change
  the line's travel times
- **THEN** the trip counts as not started and is recomputed.

#### Scenario: Recompute fails

- **WHEN** writing a recomputed trip or its event fails while staff update a line's stops
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** the line, its stops and every trip are unchanged, and no event is written.

#### Scenario: Line edit races a publication

- **WHEN** staff change a line's travel times while other staff publish a schedule of that line
- **THEN** both answer `200`
- **AND** afterwards every trip of the line that has not started has the stop times the line's committed travel
  times give.

#### Scenario: Delay survives a line edit

- **GIVEN** a trip that has not departed, delayed by 10 minutes from sequence `2`
- **WHEN** staff change the line's travel times
- **THEN** the trip's `scheduled_at` follow the new travel times
- **AND** its stops from sequence `2` are expected 10 minutes after their new `scheduled_at`.

### Requirement: Staff override the capacity of a trip

Core SHALL let staff set the capacity of one `scheduled` trip that has not started, with the new capacity of at
least 1. A withdrawn, cancelled or started trip SHALL be rejected with `422 TRIP_STATE_INVALID`, an unknown trip
with `404 TRIP_NOT_FOUND`. Setting the current capacity again SHALL change nothing.

Implements: FR-OCC-01, NFR-SEC-01, NFR-COM-06, NFR-REL-03

#### Scenario: Staff raise a trip's capacity

- **WHEN** staff send `PUT /api/v1/admin/trips/{trip_id}/capacity` with `{capacity: 100}` for a trip of capacity
  `80` that has not started
- **THEN** core answers `200` with the Trip snapshot, capacity `100` and a later `updated_at`
- **AND** the template trip's capacity and the other trips of that template are unchanged.

#### Scenario: Same capacity again

- **WHEN** staff send the trip's current capacity, for example as a retry
- **THEN** core answers `200` with the same snapshot, including the same `updated_at`, and no event is written.

#### Scenario: Trip not modifiable

- **WHEN** staff override the capacity of a withdrawn trip, a cancelled trip, or a trip whose first stop's
  `expected_at` is before now
- **THEN** core answers `422` with error code `TRIP_STATE_INVALID` and the trip is unchanged.

#### Scenario: Invalid capacity

- **WHEN** staff send capacity `0`, `2.5`, `"100"` or no capacity
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Passenger overrides capacity

- **WHEN** a passenger token or no token is sent to the capacity endpoint
- **THEN** core answers `403 FORBIDDEN` or `401 AUTHENTICATION_REQUIRED` and the trip is unchanged.

#### Scenario: Capacity override races a line edit

- **GIVEN** a trip of capacity `80` that has not started
- **WHEN** staff override its capacity to `100` while other staff change its line's travel times, in either order
- **THEN** both answer `200`
- **AND** afterwards the trip has capacity `100` and the stop times the new travel times give
- **AND** of the trip events the two requests write, the one with the later `occurred_at` carries both.

#### Scenario: Capacity override races an override schedule

- **GIVEN** a trip of capacity `80` that has not started
- **WHEN** staff override its capacity to `100` while other staff publish an override schedule that withdraws it
- **THEN** either the publication commits first and the capacity override answers `422 TRIP_STATE_INVALID`
- **OR** both answer `200` and the trip's `core.trip.withdrawn` event carries capacity `100`.

### Requirement: Each schedule and trip change writes its events

Core SHALL write, in the change's transaction, one `core.schedule.published` or `core.schedule.withdrawn` per
published or withdrawn schedule, and one trip snapshot event per changed trip: `core.trip.scheduled` when
generated or recomputed, `core.trip.withdrawn`, `core.trip.reinstated`, or `core.trip.updated` for a capacity.
Requests that change nothing SHALL write none.

Implements: FR-NET-06, NFR-REL-02

#### Scenario: Publication events

- **WHEN** staff publish a schedule that generates 19 trips
- **THEN** the outbox holds one `core.schedule.published` and 19 `core.trip.scheduled` events, each validating
  against its v1 schema, with the request's correlation id.

#### Scenario: One line edit, one network event

- **WHEN** staff change the travel times of a line with 12 trips that have not started
- **THEN** the outbox holds one `core.line.updated` and 12 `core.trip.scheduled` events
- **AND** each trip event carries the recomputed snapshot with a newer `updated_at` and the existing `trip_id`.

#### Scenario: Override reinstates trips

- **WHEN** staff withdraw an override that had replaced the base schedule's trips on one day
- **THEN** the outbox holds one `core.schedule.withdrawn`, one `core.trip.withdrawn` per override trip that has
  not started, and one `core.trip.reinstated` per base trip reinstated.

#### Scenario: Outbox write fails during publication

- **WHEN** writing an event fails while staff publish a schedule
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** the schedule is still a draft, and no trip and no event exists.

#### Scenario: Broker down

- **WHEN** the message broker is unreachable while staff publish a schedule
- **THEN** core answers `200` and the events wait in the outbox.

### Requirement: Schedule data rules hold in the database

Core's database SHALL itself reject a template trip without a departure, or with a departure outside `00:00` to
`23:59`, whoever writes it. Rolling back the schedule migration of this change SHALL never discard departures.

Implements: FR-NET-05, NFR-ARC-04

#### Scenario: Direct write bypassing the service

- **WHEN** a statement inserts a template trip with departure `NULL`, `-1` or `1440` minutes
- **THEN** the database rejects the statement and stores nothing.

#### Scenario: Migration rolled back

- **WHEN** the schedule migration of this change is rolled back and applied again on a database without template
  trips
- **THEN** both steps succeed.

#### Scenario: Rollback refused while template trips exist

- **WHEN** the schedule migration's rollback runs on a database holding a template trip
- **THEN** the rollback fails and changes nothing, and the departures are kept.

### Requirement: Generated trips carry the disruptions that cover them

Core SHALL generate each trip with the effects of the disruptions that cover it, so a trip may be generated
`cancelled` or with stops not served.

Implements: FR-DIS-04, FR-DIS-05

#### Scenario: Trip generated inside a registered cancellation

- **GIVEN** a cancellation of line `3` from `2026-12-10T14:00:00Z` to `2026-12-10T16:00:00Z`, registered before
  any trip of that day existed
- **WHEN** staff publish a schedule of line `3` with a trip departing at `14:20` on `2026-12-10`
- **THEN** that trip is generated `cancelled`, and the cancellation's `trip_ids` include it.

#### Scenario: Trip generated inside a registered diversion

- **GIVEN** a diversion of line `3` with `Santos` not served and `Cais do Sodré` as alternative for a window
- **WHEN** staff publish a schedule of line `3` whose trips are scheduled at `Santos` inside that window
- **THEN** those trips are generated with `Santos` `not_served` and alternative `Cais do Sodré`.

### Requirement: Trip events carry the effects of disruptions

The event of a generated or recomputed trip SHALL carry the trip's snapshot with disruption effects applied.

Implements: FR-DIS-06

#### Scenario: Trip generated cancelled

- **WHEN** staff publish a schedule that generates a trip inside a registered cancellation
- **THEN** the outbox holds one `core.trip.scheduled` for that trip whose snapshot has status `cancelled`.

### Requirement: Staff screens are shown to the staff role only

The web application SHALL show the staff screens for stops, lines, schedules and trips only when the signed-in token has role `staff`, SHALL send that token with every staff request, and SHALL treat core's answer as the authority on the role.
Implements: FR-ACC-04, NFR-SEC-01

#### Scenario: Staff open the staff area

- **WHEN** a user signed in with role `staff` opens `/staff`
- **THEN** the screen links to stops, lines, schedules and trips, and each staff request carries the staff token

#### Scenario: A visitor or a passenger opens a staff screen

- **WHEN** a visitor, or a user signed in with role `passenger`, opens `/staff/stops` or another staff screen
- **THEN** the screen shows that a staff account is required, and no staff request is sent

#### Scenario: Core rejects the token

- **WHEN** core answers a staff request with `401`
- **THEN** the session ends and the screen asks the user to sign in again

#### Scenario: Core rejects the role

- **WHEN** core answers a staff request with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required

### Requirement: Staff manage stops in the web application

The web application SHALL let staff list every stop with its status, create a stop with a name, latitude and longitude, edit an active stop and deactivate a stop after confirming, and SHALL show deactivated stops as read-only.
Implements: FR-NET-01, FR-NET-05

#### Scenario: Staff create and edit a stop

- **WHEN** staff create a stop with a name and a position, or change an active stop's name or position
- **THEN** core receives the values, and the list shows the stop as core returns it

#### Scenario: Staff deactivate a stop in use

- **WHEN** staff confirm the deactivation of a stop and core answers `422 STOP_IN_USE`
- **THEN** the screen says the stop is still used by a line, a trip to run or an open diversion, and the stop stays active in the list

#### Scenario: Deactivated stops are read-only

- **WHEN** the list holds a deactivated stop
- **THEN** it shows the stop's status and offers no edit or deactivation

### Requirement: Staff manage lines in the web application

The web application SHALL let staff list every line with its status, create a line with a code, a name and an ordered stop sequence with travel minutes, edit an active line's name and stops with the code shown read-only, and deactivate a line after confirming. It SHALL check the contract's stop sequence rules before sending.
Implements: FR-NET-02, FR-NET-05

#### Scenario: Staff create a line with its stops

- **WHEN** staff create a line with a code, a name and at least two active stops with travel minutes
- **THEN** core receives the stops in order with their travel minutes, and the list shows the new line

#### Scenario: The stop sequence breaks a rule

- **WHEN** the sequence has fewer than two stops, a first stop not at `0` minutes, decreasing travel minutes, more than `1440` minutes, or the same stop twice in a row
- **THEN** the form names the rule and sends nothing

#### Scenario: A stop is visited again

- **WHEN** the sequence visits a stop a second time, not in a row, as a circular or out-and-back line does
- **THEN** the form asks staff to confirm before sending

#### Scenario: The line code is taken

- **WHEN** core answers the creation with `409 LINE_CODE_TAKEN`
- **THEN** the form says another line uses the code and keeps the input

#### Scenario: A line with trips to run is deactivated

- **WHEN** staff confirm the deactivation of a line and core answers `422 LINE_IN_USE`
- **THEN** the screen says the line's schedules must be withdrawn first, and the line stays active

### Requirement: Staff define schedules in the web application

The web application SHALL let staff list a line's schedules with their status, create a draft schedule with a name, weekdays, a validity window, a priority and template trips, show a schedule with each template trip's computed stop times, and publish or withdraw a schedule after confirming.
Implements: FR-NET-03, FR-NET-04, FR-NET-05, NFR-DAT-03

#### Scenario: Staff create a draft schedule

- **WHEN** staff create a schedule with weekdays, a window of at most 366 days, a priority and template trips with a departure and a capacity
- **THEN** core receives them as entered, and the screen opens the new draft

#### Scenario: The schedule window or trips break a rule

- **WHEN** no weekday is chosen, `valid_to` is before `valid_from`, the window spans more than 366 days, or a template trip has no departure from `00:00` to `23:59` or a capacity below 1
- **THEN** the form names the rule and sends nothing

#### Scenario: A trip runs past midnight

- **WHEN** a template trip's computed stop time is `24:00` or later
- **THEN** the schedule shows the time on a 24-hour clock, marked as the next day

#### Scenario: Staff confirm a publication

- **WHEN** staff choose to publish a draft
- **THEN** the confirmation says that its trips are generated for the next 7 days and then day by day, and that passengers see the later days as planned

#### Scenario: Publication conflicts with another schedule

- **WHEN** staff publish a draft and core answers `409 SCHEDULE_CONFLICT`
- **THEN** the screen says a published schedule with the same priority shares a day, and the schedule stays a draft

#### Scenario: Staff withdraw a published schedule

- **WHEN** staff confirm the withdrawal of a schedule
- **THEN** core withdraws it, and the screen shows its new status with no publish action

### Requirement: Staff override a trip's capacity in the web application

The web application SHALL list a line's trips for a chosen service day with their Lisbon departure times, status and capacity, and SHALL let staff change the capacity of a `scheduled` trip whose first stop is expected after now.
Implements: FR-OCC-01, NFR-DAT-03

#### Scenario: Staff change the capacity of a trip to come

- **WHEN** staff set a new capacity of at least 1 for a scheduled trip that has not started
- **THEN** core receives it, and the list shows the trip with the capacity core returns

#### Scenario: Started or cancelled trips are read-only

- **WHEN** a trip is cancelled or withdrawn, or its first stop's expected time is at or before now
- **THEN** the list shows its capacity without a change action

#### Scenario: The trip started meanwhile

- **WHEN** core answers the change with `422 TRIP_STATE_INVALID`
- **THEN** the screen says the trip can no longer be changed and reloads the trips

#### Scenario: Times on a daylight-saving day

- **WHEN** the chosen service day is a day when Lisbon changes clocks
- **THEN** each trip's departure is shown in Lisbon local time for that instant

### Requirement: Staff writes are confirmed or reported as unconfirmed

The web application SHALL wait up to 10 s for each staff write without retrying it automatically. It SHALL report a write without a definitive answer as not confirmed and reload the affected list. It SHALL offer to send an update, deactivation, publication, withdrawal or capacity change again, and SHALL ask staff to check the list before creating again.
Implements: NFR-COM-05, NFR-COM-06, NFR-AVL-03

#### Scenario: Core is down during a write

- **WHEN** a staff write times out, the connection fails, or core answers `503`
- **THEN** the screen says the change was not confirmed, with the correlation id, reloads the list, and the request was sent once

#### Scenario: Another staff member is changing the same item

- **WHEN** core answers a write with `409 CONCURRENT_CHANGE`
- **THEN** the screen says nothing was changed and offers to send the change again

#### Scenario: A create is not confirmed

- **WHEN** the creation of a stop, line or schedule is not confirmed
- **THEN** the screen asks staff to check the reloaded list before creating it again, and does not resend it by itself

### Requirement: Core keeps a rolling window of generated trips

Core SHALL store trips only within the window, today in `Europe/Lisbon` and the 6 days after it. At least once an
hour, without a staff request, core SHALL apply the highest-priority rule to each active line's window and
generate its missing trips with the effects of the disruptions that cover them, writing each trip's event.

Implements: FR-NET-03, FR-NET-04, FR-DIS-04, FR-DIS-05, NFR-PRF-03, NFR-DAT-03

#### Scenario: A new day enters the window

- **GIVEN** a schedule of line `3` for every day from `2026-12-10` to `2027-01-31`, published at
  `2026-12-10T09:00:00Z`, so trips exist for `2026-12-10` to `2026-12-16`
- **WHEN** the rolling generation runs at `2026-12-11T00:30:00Z`
- **THEN** the trips of `2026-12-17` are generated, each with a random `trip_id` and one `core.trip.scheduled`
- **AND** no trip of `2026-12-18` or later exists.

#### Scenario: The window follows the Lisbon date in summer time

- **GIVEN** a published schedule of line `3` covering June 2027
- **WHEN** the rolling generation runs at `2027-06-01T23:30:00Z`, which is `2027-06-02T00:30` in Lisbon
- **THEN** the trips of `2027-06-08` are generated.

#### Scenario: A day entering the window has trips past midnight

- **GIVEN** a published schedule with a trip departing at `23:30` on a line with `travel_minutes` `0`, `40`, `75`
- **WHEN** the rolling generation generates service day `2026-12-18`
- **THEN** that trip has stop times `23:30`, `24:10` and `24:45` and `scheduled_at` `2026-12-18T23:30:00Z`,
  `2026-12-19T00:10:00Z` and `2026-12-19T00:45:00Z`.

#### Scenario: A day enters the window inside a registered cancellation

- **GIVEN** a cancellation of line `3` for `2026-12-24`, registered on `2026-12-10` before any trip of that day
  existed
- **WHEN** the rolling generation generates `2026-12-24` on `2026-12-18`
- **THEN** the trips of line `3` on `2026-12-24` are generated `cancelled`, the cancellation's `trip_ids` include
  them, and each `core.trip.scheduled` carries status `cancelled`.

#### Scenario: The holiday override wins the day that enters the window

- **GIVEN** a published base schedule of priority `0` and a published holiday schedule of priority `1` for
  `2026-12-25` only, both published while `2026-12-25` was beyond the window
- **WHEN** `2026-12-25` enters the window
- **THEN** only the holiday schedule's trips are generated for that day.

#### Scenario: No trip is stored after the window

- **WHEN** staff publish, override and withdraw schedules and the rolling generation runs over several days
- **THEN** no stored trip ever has a service day after the window's last day at the time it was written.

### Requirement: Rolling generation is safe to repeat, miss and interrupt

Each run of the rolling generation SHALL be idempotent: it never creates a second trip for the same template
trip and service day, never generates a day before today in Lisbon or a run that has departed, and makes up
every day of the window that a missed run left out. A failed run SHALL change nothing it had not committed and
SHALL never affect core's API.

Implements: FR-NET-03, NFR-COM-06, NFR-DAT-03

#### Scenario: The generation runs twice

- **WHEN** the rolling generation runs twice in the same hour
- **THEN** the second run creates no trip and writes no event.

#### Scenario: Runs were missed

- **GIVEN** core's worker was stopped from `2026-12-11T10:00:00Z` to `2026-12-14T10:00:00Z`
- **WHEN** the rolling generation runs at `2026-12-14T10:05:00Z`
- **THEN** every day from `2026-12-14` to `2026-12-20` has the trips of its winning schedule
- **AND** no trip is generated for `2026-12-11` to `2026-12-13`, nor for a run of `2026-12-14` that departed
  before `10:05Z`.

#### Scenario: A schedule is published while the generation runs

- **WHEN** staff publish a schedule of line `3` while the rolling generation is reconciling line `3`
- **THEN** both complete, one after the other
- **AND** each template trip of line `3` has at most one trip per service day.

#### Scenario: The database is unavailable

- **WHEN** the rolling generation cannot reach core's database or a statement exceeds its timeout
- **THEN** the run's open transaction is rolled back, the run is retried with the worker's backoff, and core's
  API keeps answering reads from the database as before.

#### Scenario: A deactivated line

- **WHEN** the rolling generation runs for a line that was deactivated
- **THEN** no trip of that line is generated.

### Requirement: The schedule window limit holds in the database

Core's database SHALL itself reject a schedule whose `valid_to` is before its `valid_from` or whose window spans
more than 366 service days, whoever writes it. Rolling back the migration that raised the limit from 90 days
SHALL never discard or shorten a schedule.

Implements: FR-NET-04, FR-NET-05, NFR-ARC-04

#### Scenario: Direct write of a window that is too long

- **WHEN** a statement inserts a schedule from `2027-01-01` to `2028-01-01`, which spans 366 days, and another to
  `2028-01-02`
- **THEN** the database stores the first and rejects the second.

#### Scenario: Migration rolled back

- **WHEN** the migration's rollback runs on a database whose schedules all span at most 90 days, and the
  migration is applied again
- **THEN** both steps succeed, and the limit is 90 days after the rollback and 366 days after the new apply.

#### Scenario: Rollback refused while a longer schedule exists

- **WHEN** the migration's rollback runs on a database holding a schedule that spans more than 90 days
- **THEN** the rollback fails and changes nothing, and the schedule is kept.
