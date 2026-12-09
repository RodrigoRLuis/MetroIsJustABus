# disruptions Specification

## Purpose
Lets staff register, manage and list delays, cancellations and diversions in any status, and defines how core
applies each one to trips, so that every passenger-facing read and every consumer of trip events sees the change to
normal operation.

## Requirements

### Requirement: Staff register disruptions

Core SHALL let staff register a disruption with `POST /api/v1/admin/disruptions`, giving its type, passenger-facing
description, `starts_at`, optional `ends_at` and scope, and SHALL answer `201` with the disruption, its derived
status and its expanded `line_ids`, `stop_ids` and `trip_ids`. A malformed body SHALL be rejected with
`400 VALIDATION_ERROR`.

Implements: FR-DIS-01, NFR-SEC-01

#### Scenario: Staff register a planned diversion

- **GIVEN** at `2026-12-01T09:30:00Z` line `3` serves stop `Santos`, and stop `Cais do Sodré` is active
- **WHEN** staff register a diversion from `2026-12-07T06:00:00Z` to `2026-12-07T20:00:00Z` on line `3`, with
  `Santos` not served and `Cais do Sodré` as its alternative
- **THEN** core answers `201` with status `planned`, `line_ids` holding line `3`, `stop_ids` holding `Santos`, and
  `trip_ids` holding every trip of line `3` scheduled at `Santos` inside the window.

#### Scenario: Window ends before it starts

- **WHEN** staff register a disruption whose `ends_at` is at or before its `starts_at`
- **THEN** core answers `400` with error code `VALIDATION_ERROR` and writes nothing.

#### Scenario: Passenger registers a disruption

- **WHEN** a caller with role `passenger` sends `POST /api/v1/admin/disruptions`
- **THEN** core answers `403` with error code `FORBIDDEN` and writes nothing.

#### Scenario: Anonymous caller registers a disruption

- **WHEN** a caller without a valid token sends `POST /api/v1/admin/disruptions`
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED` and writes nothing.

#### Scenario: Database down while registering

- **WHEN** core's database is unavailable while staff register a disruption
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no disruption, trip change or event is stored.

### Requirement: The scope fits the disruption type

Core SHALL accept only these scopes, and SHALL reject any other with `422 INVALID_DISRUPTION_SCOPE`: a delay names
exactly one trip, `delay_minutes` and a `delay_from_sequence` within that trip's stops; a cancellation names
active lines or existing trips, not both; a diversion names active lines and stops not served, each served by one
of those lines. Named trips SHALL be neither withdrawn nor finished.

Implements: FR-DIS-01, FR-DIS-03, FR-DIS-04, FR-DIS-05

#### Scenario: Delay naming two trips

- **WHEN** staff register a delay whose `trip_ids` holds two trips
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE` and writes nothing.

#### Scenario: Delay starting past the last stop

- **WHEN** staff register a delay with `delay_from_sequence` `5` for a trip with 4 stops
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Cancellation naming lines and trips

- **WHEN** staff register a cancellation with both `line_ids` and `trip_ids`
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Diverted stop not on the line

- **WHEN** staff register a diversion on line `3` naming a stop that line `3` does not serve
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Unknown or deactivated line

- **WHEN** staff register a cancellation naming a line that does not exist or is deactivated
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Finished trip

- **WHEN** staff register a delay for a trip whose last stop's `expected_at` is before now
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

### Requirement: Alternative stops are active when a diversion is saved

Core SHALL, in the transaction that registers a diversion, check that every alternative stop exists and is active,
holding it so that it cannot be deactivated until the diversion is committed. An unknown or deactivated
alternative SHALL be rejected with `422 INVALID_DISRUPTION_SCOPE`. A lock wait that runs out SHALL answer
`409 CONCURRENT_CHANGE`.

Implements: FR-DIS-05, NFR-COM-06

#### Scenario: Deactivated alternative stop

- **WHEN** staff register a diversion whose alternative stop is deactivated
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE` and writes nothing.

#### Scenario: Diversion races a stop deactivation

- **WHEN** staff register a diversion naming stop `S` as alternative while other staff deactivate `S`
- **THEN** either the diversion is stored and the deactivation answers `422` with error code `STOP_IN_USE`, or the
  deactivation is stored and the diversion answers `422` with error code `INVALID_DISRUPTION_SCOPE` or `409` with
  error code `CONCURRENT_CHANGE`
- **AND** never are both stored.

### Requirement: Repeated registration is safe

Core SHALL accept an optional `Idempotency-Key` on registration. A repeat with the same key and the same body SHALL
answer `201` with the first result and write nothing. A repeat with the same key and another body SHALL answer
`409 IDEMPOTENCY_CONFLICT`. Without a key, each request registers a new disruption.

Implements: NFR-COM-06, NFR-REL-01

#### Scenario: Retried registration

- **WHEN** staff send the same registration twice with the same `Idempotency-Key`, because the first response was
  lost
- **THEN** both answers are `201` with the same `disruption_id`
- **AND** one disruption exists, every delay is applied once, and the outbox holds one `core.disruption.registered`.

#### Scenario: Key reused for another body

- **WHEN** staff send a registration with a key already used for a different body
- **THEN** core answers `409` with error code `IDEMPOTENCY_CONFLICT` and writes nothing.

#### Scenario: Concurrent requests with one key

- **WHEN** two registrations with the same key and body arrive at the same time
- **THEN** both answer `201` with the same `disruption_id`, and one disruption exists.

### Requirement: Staff preview a disruption

Core SHALL let staff preview a disruption with `POST /api/v1/admin/disruptions/preview`, taking the registration
body and validating it in the same way, and SHALL answer `200` with the `line_ids`, `stop_ids` and `trip_ids` that
registration would affect now. Preview SHALL store nothing, change no trip and write no event.

Implements: FR-DIS-01, NFR-SEC-01

#### Scenario: Preview a line-wide cancellation

- **WHEN** staff preview a cancellation of line `3` from `14:00` to `16:00`
- **THEN** core answers `200` with the trips registration would cancel
- **AND** no disruption, trip change or event is stored.

#### Scenario: Preview an invalid scope

- **WHEN** staff preview a delay naming two trips
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Passenger previews

- **WHEN** a caller with role `passenger` previews a disruption
- **THEN** core answers `403` with error code `FORBIDDEN`.

### Requirement: A disruption applies within its effective window

A disruption's effective window SHALL run from `starts_at` to the earlier of `ends_at` and `resolved_at`, open-ended
when both are unset, and SHALL be empty once withdrawn. Trips and stops SHALL be matched by `scheduled_at`. Its
status SHALL be derived from the window and the clock, so a planned disruption becomes active at its start time
without any action.

Implements: FR-DIS-07, FR-DIS-02, FR-INF-07

#### Scenario: Planned disruption becomes active

- **GIVEN** a disruption registered with `starts_at` `2026-12-07T06:00:00Z` and its effects already on its trips
- **WHEN** a passenger lists disruptions at `2026-12-07T06:00:01Z`
- **THEN** its status is `active`, with no write and no event at `06:00`.

#### Scenario: A delay does not move a trip into a cancellation

- **GIVEN** a trip scheduled to depart at `13:55` and delayed by 10 minutes at its first stop
- **WHEN** staff cancel its line from `14:00` to `16:00`
- **THEN** the trip is not cancelled, because its first stop is scheduled at `13:55`.

### Requirement: A cancellation cancels its trips

Core SHALL mark as `cancelled` every trip of a named line whose first stop is scheduled inside the effective window,
and every named trip whose first stop is scheduled before the window's end. Cancelled trips SHALL show as cancelled
in every passenger-facing read.

Implements: FR-DIS-04, FR-INF-07, NFR-DAT-03

#### Scenario: Line cancelled for two hours

- **GIVEN** trips of line `3` departing at `13:40`, `14:20`, `15:50` and `16:05`, 30 minutes each
- **WHEN** staff cancel line `3` from `14:00` to `16:00`
- **THEN** the `14:20` and `15:50` trips are `cancelled`
- **AND** the `13:40` and `16:05` trips stay `scheduled`.

#### Scenario: Running trip cancelled by name

- **WHEN** at `14:05` staff cancel by name the trip that departed at `13:40` and has not reached its last stop
- **THEN** the trip is `cancelled`, and the stops it already served keep their times.

#### Scenario: Trip of the previous service day past midnight

- **GIVEN** a trip of service day `2026-12-18` departing at local time `24:35`, scheduled at
  `2026-12-19T00:35:00Z`
- **WHEN** staff cancel its line from `2026-12-19T00:00:00Z` to `2026-12-19T02:00:00Z`
- **THEN** the trip is `cancelled`.

#### Scenario: Cancelled trip in departures

- **WHEN** a passenger lists departures at a stop of a cancelled trip
- **THEN** the departure is listed with status `cancelled`.

### Requirement: A delay shifts the remaining stops of its trip

Core SHALL add `delay_minutes` to the `expected_at` of every stop of the delayed trip from `delay_from_sequence` on
that is scheduled before the window's end. `scheduled_at` SHALL never change, and the shift SHALL be elapsed time,
unaffected by clock changes.

Implements: FR-DIS-03, FR-INF-07, NFR-DAT-03

#### Scenario: Running trip delayed

- **GIVEN** a trip with stops scheduled at `07:15`, `07:22`, `07:28` and `07:35` UTC on `2026-12-07`
- **WHEN** at `07:20` staff register a delay of 10 minutes from sequence `2`
- **THEN** its stops are expected at `07:15`, `07:32`, `07:38` and `07:45`, with `scheduled_at` unchanged.

#### Scenario: Delay across the clocks going back

- **GIVEN** a trip of service day `2026-10-25` with stops scheduled at `2026-10-24T23:50:00Z`,
  `2026-10-25T00:30:00Z` and `2026-10-25T02:10:00Z`
- **WHEN** at `2026-10-25T00:10:00Z` staff register a delay of 30 minutes from sequence `2`
- **THEN** stops 2 and 3 are expected at `2026-10-25T01:00:00Z` and `2026-10-25T02:40:00Z`.

### Requirement: A diversion marks the stops not served

Core SHALL mark as `not_served`, with the given `alternative_stop_id` or none, each named stop on every trip of the
named lines scheduled at that stop inside the effective window. Other stops and other lines' trips SHALL be
unchanged.

Implements: FR-DIS-05, FR-INF-07

#### Scenario: Stop diverted for a day

- **GIVEN** a diversion of line `3` on `2026-12-07` from `06:00` to `20:00`, with `Santos` not served and
  `Cais do Sodré` as alternative
- **THEN** every trip of line `3` scheduled at `Santos` inside the window has that stop `not_served` with
  alternative `Cais do Sodré`
- **AND** a trip of line `3` scheduled at `Santos` at `20:10` serves `Santos`
- **AND** a trip of line `15E` that also serves `Santos` is unchanged.

#### Scenario: Diverted stop without an alternative

- **WHEN** staff divert line `3` away from `Santos` without an alternative
- **THEN** the affected stops are `not_served` with `alternative_stop_id` null.

### Requirement: Effects never rewrite what has passed

Core SHALL change no stop whose stored `expected_at` is at or before now, and no trip whose last stop has passed,
whenever it applies, updates, resolves or withdraws a disruption.

Implements: FR-HIS-01, NFR-DAT-03

#### Scenario: Delay withdrawn while the trip runs

- **GIVEN** a trip delayed by 10 minutes from sequence `2`, now past its stop `2`
- **WHEN** staff withdraw the delay
- **THEN** stop `2` keeps its delayed `expected_at`, and the later stops are expected at their `scheduled_at`.

#### Scenario: Cancellation resolved after its trips ran

- **WHEN** staff resolve a cancellation after the last stop of every trip it cancelled
- **THEN** those trips stay `cancelled` and no trip event is written.

### Requirement: Combined disruptions on one trip resolve deterministically

Core SHALL combine every disruption that applies to a trip, whatever their registration order: delays add, each
from its own stop; delays and diversions apply independently; a cancelled trip keeps the other effects on its stops;
for a stop named by two diversions, the latest registered decides.

Implements: FR-DIS-03, FR-DIS-04, FR-DIS-05

#### Scenario: Two delays on one trip

- **WHEN** a trip has a delay of 5 minutes from sequence `2` and another of 10 minutes from sequence `4`
- **THEN** stops `2` and `3` are 5 minutes late, and stops `4` onward are 15 minutes late.

#### Scenario: Two diversions of one stop

- **WHEN** a diversion names `Cais do Sodré` as the alternative to `Santos`, and a later one names `Rato`
- **THEN** the affected stops show alternative `Rato`
- **AND** once the later diversion is withdrawn, the stops that have not passed show `Cais do Sodré` again.

#### Scenario: Cancellation withdrawn from a delayed trip

- **GIVEN** a trip delayed by 10 minutes, then cancelled
- **WHEN** staff withdraw the cancellation before the trip departs
- **THEN** the trip is `scheduled` again and still 10 minutes late.

### Requirement: Staff update a disruption

Core SHALL let staff change the `description`, `ends_at` or `delay_minutes` of a disruption that is neither resolved
nor withdrawn with `PATCH /api/v1/admin/disruptions/{disruption_id}`, re-apply it to its trips and answer `200`.
`delay_minutes` on another type SHALL be rejected with `422 INVALID_DISRUPTION_SCOPE`.

Implements: FR-DIS-02, FR-DIS-03, NFR-SEC-01

#### Scenario: Delay grows

- **WHEN** staff change a 10-minute delay to 15 minutes
- **THEN** the trip's stops from the delay's sequence that have not passed are 15 minutes late, not 25.

#### Scenario: Cancellation shortened

- **WHEN** staff move the `ends_at` of a line cancellation from `16:00` to `15:00`
- **THEN** the trips departing from `15:00` to `16:00` that have not departed are `scheduled` again.

#### Scenario: Description only

- **WHEN** staff change only the description
- **THEN** core answers `200`, no trip changes, and only `core.disruption.updated` is written.

#### Scenario: Delay minutes on a cancellation

- **WHEN** staff send `delay_minutes` for a cancellation
- **THEN** core answers `422` with error code `INVALID_DISRUPTION_SCOPE`.

#### Scenario: Closed disruption

- **WHEN** staff update a resolved or withdrawn disruption
- **THEN** core answers `422` with error code `DISRUPTION_CLOSED`.

#### Scenario: Unknown disruption

- **WHEN** staff update a disruption id that does not exist
- **THEN** core answers `404` with error code `DISRUPTION_NOT_FOUND`.

#### Scenario: Passenger updates a disruption

- **WHEN** a caller with role `passenger` updates a disruption
- **THEN** core answers `403` with error code `FORBIDDEN`.

### Requirement: Staff resolve a disruption

Core SHALL let staff resolve an open disruption with `POST /api/v1/admin/disruptions/{disruption_id}/resolution`,
setting `resolved_at` to now, and SHALL keep the disruption as history: it is never deleted and stays a timetable
notice over its effective window.

Implements: FR-DIS-02, FR-HIS-01, NFR-SEC-01

#### Scenario: Resolve a delay

- **WHEN** staff resolve a delay at `07:30`
- **THEN** core answers `200` with status `resolved`
- **AND** the trip's stops scheduled from `07:30` that have not passed are expected at their `scheduled_at`.

#### Scenario: Resolved disruption as history

- **WHEN** a passenger reads the timetable of the line for the disruption's date after it was resolved
- **THEN** the disruption is a notice with status `resolved`.

#### Scenario: Repeated resolution

- **WHEN** staff resolve a disruption that is already resolved or withdrawn
- **THEN** core answers `422` with error code `DISRUPTION_CLOSED` and writes nothing.

#### Scenario: Passenger resolves a disruption

- **WHEN** a caller with role `passenger` resolves a disruption
- **THEN** core answers `403` with error code `FORBIDDEN`.

### Requirement: Staff withdraw a disruption

Core SHALL let staff withdraw an open disruption with `POST /api/v1/admin/disruptions/{disruption_id}/withdrawal`,
setting `withdrawn_at` to now and reverting its effects on stops and trips that have not passed. A trip that
becomes `scheduled` again SHALL take the stop times its line gives now.

Implements: FR-DIS-02, FR-DIS-04, NFR-SEC-01

#### Scenario: Cancellation registered by mistake

- **GIVEN** a cancellation of line `3` for tomorrow, after which staff added a stop to line `3`
- **WHEN** staff withdraw the cancellation
- **THEN** core answers `200` with status `withdrawn`
- **AND** tomorrow's trips are `scheduled`, with the same `trip_id`, serving the new stop.

#### Scenario: Repeated withdrawal

- **WHEN** staff withdraw a disruption that is already withdrawn or resolved
- **THEN** core answers `422` with error code `DISRUPTION_CLOSED` and writes nothing.

#### Scenario: Unknown disruption

- **WHEN** staff withdraw a disruption id that does not exist
- **THEN** core answers `404` with error code `DISRUPTION_NOT_FOUND`.

### Requirement: Each disruption change writes its events

Core SHALL write, in the change's transaction, one `core.disruption.registered`, `.updated`, `.resolved` or
`.withdrawn`, and one trip snapshot event per changed trip carrying `cause_disruption_id`: `core.trip.cancelled`,
`core.trip.reinstated` when a cancellation is removed, else `core.trip.delayed` when expected times changed, else
`core.trip.diverted`. Removing a delay or diversion SHALL use the type applying it would.

Implements: FR-DIS-06, FR-NET-06, NFR-REL-02

#### Scenario: Registration events

- **WHEN** staff register a cancellation that cancels 4 trips
- **THEN** the outbox holds one `core.disruption.registered` and 4 `core.trip.cancelled` events, each validating
  against its v1 schema, with the disruption's id as `cause_disruption_id` and the request's correlation id.

#### Scenario: Delay removed

- **WHEN** staff withdraw a delay from a trip that has not departed
- **THEN** the outbox holds one `core.disruption.withdrawn` and one `core.trip.delayed` whose snapshot has
  `expected_at` equal to `scheduled_at`.

#### Scenario: Outbox write fails

- **WHEN** writing an event fails while staff register a disruption
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no disruption, trip change or event is stored.

#### Scenario: Broker down

- **WHEN** the message broker is unreachable while staff register a disruption
- **THEN** core answers `201` and the events wait in the outbox.

### Requirement: Concurrent disruption writes lose no effect

Core SHALL serialize disruption writes that touch the same trips, so that every committed disruption is applied to
each trip it covers. A write that cannot get its locks within the lock wait SHALL answer `409 CONCURRENT_CHANGE`
and change nothing.

Implements: NFR-COM-06, FR-DIS-03

#### Scenario: Two delays registered at once

- **WHEN** two staff members register delays of 5 and 10 minutes from sequence `2` on the same trip at the same
  time
- **THEN** both answer `201`, or one answers `409` with error code `CONCURRENT_CHANGE` and changes nothing
- **AND** the trip's expected times equal the sum of the delays that were stored.

### Requirement: Staff list disruptions in any status

Core SHALL let staff list disruptions with `GET /api/v1/admin/disruptions`, in every status (planned, active,
resolved and withdrawn), each as its `disruption-v1` snapshot with the status derived now. The optional filters
`status`, `line_id` and `stop_id` SHALL apply together with the period; `line_id` and `stop_id` SHALL match as in
the public list of disruptions.

Implements: FR-DIS-02, FR-ACC-04, NFR-SEC-01

#### Scenario: Every status is listed

- **GIVEN** at `2026-12-07T12:00:00Z` four disruptions: one starting on `2026-12-08`, one open-ended that started at
  `2026-12-07T06:00:00Z`, one resolved at `2026-12-07T10:00:00Z`, and one withdrawn
- **WHEN** staff list disruptions without filters
- **THEN** core answers `200` with all four, with status `planned`, `active`, `resolved` and `withdrawn`.

#### Scenario: Status filter

- **WHEN** staff list disruptions with `status` `resolved`
- **THEN** only disruptions whose derived status is `resolved` are listed, including one whose `ends_at` passed
  without any staff action.

#### Scenario: Filter by line

- **GIVEN** a cancellation of line `3`, a diversion of line `3` at `Santos`, and a cancellation of line `15E`
- **WHEN** staff list disruptions with the `line_id` of line `3`
- **THEN** the two disruptions of line `3` are listed and the cancellation of line `15E` is not.

#### Scenario: Filter by stop

- **GIVEN** line `3` serves `Santos` and `Rato`, and line `28` does not serve `Santos`
- **AND** a diversion of line `3` at `Santos`, a diversion of line `3` at `Rato`, a cancellation of line `3` and a
  cancellation of line `28`
- **WHEN** staff list disruptions with the `stop_id` of `Santos`
- **THEN** the diversion at `Santos` and the cancellation of line `3` are listed
- **AND** the diversion at `Rato` and the cancellation of line `28` are not.

#### Scenario: Passenger lists disruptions

- **WHEN** a caller with role `passenger` sends `GET /api/v1/admin/disruptions`
- **THEN** core answers `403` with error code `FORBIDDEN`.

#### Scenario: Anonymous caller lists disruptions

- **WHEN** a caller without a valid token sends `GET /api/v1/admin/disruptions`
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`.

#### Scenario: Database down while listing

- **WHEN** core's database is unavailable while staff list disruptions
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`.

### Requirement: The staff list filters by period

Core SHALL list a disruption for `from` and `until` when its window overlaps `[from, until)`. The window starts at
`starts_at` and ends at the earliest set value of `ends_at`, `resolved_at` and `withdrawn_at`, open-ended when none
is set. A window ending at or before `starts_at` SHALL count as the instant `starts_at`. A missing bound leaves that
side open. A `from` not before `until` SHALL be rejected with `400 VALIDATION_ERROR`.

Implements: FR-HIS-02, FR-DIS-02, NFR-DAT-03

#### Scenario: Open-ended disruption resolved early

- **GIVEN** an open-ended cancellation from `2026-12-01T08:00:00Z`, resolved at `2026-12-03T10:00:00Z`
- **WHEN** staff list the period from `2026-12-02T00:00:00Z` until `2026-12-03T00:00:00Z`
- **THEN** the cancellation is listed
- **AND** it is not listed for the period from `2026-12-05T00:00:00Z` until `2026-12-06T00:00:00Z`.

#### Scenario: Withdrawn disruption stays in history

- **GIVEN** a diversion from `2026-12-07T06:00:00Z` to `2026-12-07T20:00:00Z`, withdrawn at `2026-12-07T09:00:00Z`
- **WHEN** staff list the period from `2026-12-07T08:00:00Z` until `2026-12-07T09:30:00Z`
- **THEN** the diversion is listed with status `withdrawn`
- **AND** it is not listed for the period from `2026-12-07T12:00:00Z` until `2026-12-07T14:00:00Z`.

#### Scenario: Withdrawn before it started

- **GIVEN** a cancellation from `2026-12-10T14:00:00Z` to `2026-12-10T16:00:00Z`, withdrawn at
  `2026-12-08T09:00:00Z`
- **WHEN** staff list the period from `2026-12-10T00:00:00Z` until `2026-12-11T00:00:00Z`
- **THEN** the cancellation is listed with status `withdrawn`
- **AND** it is not listed for the period from `2026-12-08T00:00:00Z` until `2026-12-09T00:00:00Z`, which holds its
  withdrawal but not its start.

#### Scenario: Period bounds are half-open

- **WHEN** staff list the period from `2026-12-07T08:00:00Z` until `2026-12-07T10:00:00Z`
- **THEN** a disruption that ended at `2026-12-07T08:00:00Z` is not listed, one starting at `2026-12-07T10:00:00Z` is
  not listed, and one starting at `2026-12-07T08:00:00Z` is listed.

#### Scenario: Reversed or empty period

- **WHEN** staff list disruptions with `from` `2026-12-08T00:00:00Z` and `until` `2026-12-07T00:00:00Z`, or with
  `from` equal to `until`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Period on the day the clocks go back

- **GIVEN** the Lisbon calendar day `2026-10-25` lasts 25 hours, from `2026-10-24T23:00:00Z` to
  `2026-10-26T00:00:00Z`
- **AND** two diversions starting at `2026-10-25T00:30:00Z` and `2026-10-25T01:30:00Z`, both at `01:30` local time, a
  delay starting at `2026-10-25T23:30:00Z`, and a cancellation that ended at `2026-10-24T23:00:00Z`
- **WHEN** staff list the period from `2026-10-24T23:00:00Z` until `2026-10-26T00:00:00Z`
- **THEN** the delay and both diversions are listed, the diversion starting at `2026-10-25T01:30:00Z` before the one
  starting at `2026-10-25T00:30:00Z`
- **AND** the cancellation is not listed.

#### Scenario: Disruption crossing midnight

- **GIVEN** a cancellation from `2026-12-18T23:30:00Z` to `2026-12-19T01:00:00Z`
- **WHEN** staff list the period from `2026-12-18T00:00:00Z` until `2026-12-19T00:00:00Z`, and the period from
  `2026-12-19T00:00:00Z` until `2026-12-20T00:00:00Z`
- **THEN** the cancellation is listed in both.

### Requirement: The staff list is paged in a stable order

Core SHALL order the staff list by `starts_at` descending, then `disruption_id` descending, in pages of at most
`limit` items linked by an opaque cursor. A malformed filter, cursor or limit SHALL be rejected with
`400 VALIDATION_ERROR`.

Implements: FR-HIS-02, FR-DIS-02

#### Scenario: Pages are stable while disruptions change

- **GIVEN** five disruptions, two of them with the same `starts_at`
- **WHEN** staff read the list with `limit` `2`, following `next_cursor`, while other staff resolve one of them and
  change the description of another between pages
- **THEN** the three pages hold each of the five disruptions exactly once, ordered by `starts_at` descending, then
  `disruption_id` descending
- **AND** the last page has `next_cursor` null.

#### Scenario: Malformed filter

- **WHEN** staff list disruptions with `status` `ended`, a `line_id` that is not a UUID, a `from` without a time
  zone, a cursor core did not issue, or `limit` `0`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

### Requirement: Staff read one disruption

Core SHALL let staff read one disruption in any status with `GET /api/v1/admin/disruptions/{disruption_id}`,
answering `200` with its `disruption-v1` snapshot and the status derived now, or `404 DISRUPTION_NOT_FOUND` when no
disruption has that id.

Implements: FR-DIS-02, FR-ACC-04, NFR-SEC-01

#### Scenario: Read a withdrawn disruption

- **WHEN** staff read a withdrawn cancellation
- **THEN** core answers `200` with status `withdrawn` and the `trip_ids` it affected.

#### Scenario: Unknown disruption id

- **WHEN** staff read a disruption id that does not exist
- **THEN** core answers `404` with error code `DISRUPTION_NOT_FOUND`.

#### Scenario: Malformed disruption id

- **WHEN** staff read a disruption with an id that is not a UUID
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Passenger reads a disruption

- **WHEN** a caller with role `passenger` reads a disruption
- **THEN** core answers `403` with error code `FORBIDDEN`.

#### Scenario: Anonymous caller reads a disruption

- **WHEN** a caller without a valid token reads a disruption
- **THEN** core answers `401` with error code `AUTHENTICATION_REQUIRED`.

### Requirement: Staff list and read disruptions in the web application

The web application SHALL let staff list disruptions in every status, filtered by status and line and paged with the list's cursor, and SHALL show one disruption with its window in Lisbon time, its scope and the trips it affected. It SHALL show these screens only to the role `staff`, and SHALL treat core's answer as the authority on the role.
Implements: FR-DIS-02, FR-ACC-04, NFR-SEC-01, NFR-DAT-03

#### Scenario: Staff list resolved disruptions as history

- **WHEN** staff open the disruption list and filter it by the status `resolved`
- **THEN** core receives `status=resolved` with the staff token, and the list shows each resolved disruption with its type, status and window

#### Scenario: Staff load the next page

- **WHEN** core answers a page with a `next_cursor` and staff choose "Load more"
- **THEN** core receives that cursor with the same filters, and the list keeps the first page and adds the next

#### Scenario: Core is down

- **WHEN** the disruption list read times out or answers `503` twice
- **THEN** the screen shows that the data could not be loaded, with the correlation id and a retry, and the staff menu keeps working

#### Scenario: A passenger opens the disruption screens

- **WHEN** a user signed in with role `passenger` opens `/staff/disruptions`
- **THEN** the screen shows that a staff account is required, and no request is sent to core

### Requirement: Staff register a disruption in the web application

The web application SHALL let staff register a disruption with its type, passenger-facing description, a start and an optional end typed in Lisbon time, and the scope its type allows. It SHALL check the form before sending, SHALL offer a preview of what the disruption would affect, and SHALL send each registration with an `Idempotency-Key` kept for the unchanged draft.
Implements: FR-DIS-01, FR-ACC-04, NFR-COM-05, NFR-COM-06, NFR-DAT-03

#### Scenario: Staff register a line cancellation

- **WHEN** staff register a cancellation of a line with a description and a window, after previewing it
- **THEN** core receives the preview and then the registration with `line_ids`, the window as UTC instants and an `Idempotency-Key`, and the screen confirms the registration

#### Scenario: The form asks for the type's scope

- **WHEN** staff choose a delay, a cancellation or a diversion
- **THEN** the form asks for one trip with a starting stop and minutes, for lines or trips, or for lines with the stops not served and optional alternatives

#### Scenario: The form breaks a rule

- **WHEN** the description is empty, the end is not after the start, or the type's scope is missing
- **THEN** the screen names the problem and sends nothing

#### Scenario: A time that does not exist in Lisbon

- **WHEN** staff type a start of `01:30` on the day Lisbon moves its clocks forward
- **THEN** the screen says that time does not exist in Lisbon and sends nothing

#### Scenario: A window across the clock change

- **WHEN** staff type a start of `00:30` and an end of `03:00` on the day Lisbon moves its clocks forward
- **THEN** core receives `00:30Z` and `02:00Z`

#### Scenario: The registration is not confirmed

- **WHEN** core does not answer a registration in time
- **THEN** the screen says the registration was not confirmed, reloads the list and offers to send it again, and sending it again reuses the same `Idempotency-Key`

#### Scenario: Core rejects the scope

- **WHEN** core answers `422 INVALID_DISRUPTION_SCOPE`
- **THEN** the screen says the scope does not fit the type and keeps the input

#### Scenario: Core rejects the role on registration

- **WHEN** core answers a registration with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required

### Requirement: Staff update, resolve and withdraw a disruption in the web application

The web application SHALL let staff change the description, end and, for a delay, the minutes of a disruption that is neither resolved nor withdrawn, and resolve or withdraw it after confirming. It SHALL show a resolved or withdrawn disruption as read-only.
Implements: FR-DIS-02, NFR-COM-05, NFR-COM-06

#### Scenario: Staff extend a disruption

- **WHEN** staff change the end of an active disruption
- **THEN** core receives only the changed fields as UTC instants, and the screen shows the disruption as core returns it

#### Scenario: Staff resolve a disruption

- **WHEN** staff confirm the resolution of an active disruption
- **THEN** core receives the resolution, and the screen shows the disruption as resolved and read-only

#### Scenario: The disruption was closed meanwhile

- **WHEN** core answers a resolution or a withdrawal with `422 DISRUPTION_CLOSED`
- **THEN** the screen says the disruption is already closed and reloads it

#### Scenario: Another staff member changes it at the same time

- **WHEN** core answers an update with `409 CONCURRENT_CHANGE`
- **THEN** the screen says nothing was changed and offers to send it again

#### Scenario: The session expired

- **WHEN** core answers an update with `401`
- **THEN** the session ends and the screen asks the user to sign in again
