# Spec Delta

## ADDED Requirements

### Requirement: Staff create draft schedules

Core SHALL let staff create a draft schedule for an active line from a name, days of the week, a window of at
most 90 service days, a priority and at least one template trip. Each template trip is a departure from `00:00`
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

#### Scenario: Two template trips with the same departure

- **WHEN** staff create a schedule with two trips that both depart at `08:00`, with capacities `80` and `60`
- **THEN** core answers `201` with both template trips, each with its own `schedule_trip_id`.

#### Scenario: Malformed schedule

- **WHEN** staff create a schedule with a blank name, no trips, a departure `24:00` or `7:15`, a capacity `0`,
  days `[0]` or `[1, 1]`, a field the contract does not define, or a line id that is not a UUID
- **THEN** core answers `400` with error code `VALIDATION_ERROR`
- **AND** no schedule is created.

#### Scenario: Window breaks the schedule rules

- **WHEN** staff create a schedule whose `valid_to` is before its `valid_from`, or whose window spans more than 90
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
generate trips for days before today in Lisbon, nor for runs that departed before now.

Implements: FR-NET-03, FR-NET-04, FR-OCC-01, NFR-DAT-03

#### Scenario: Staff publish a schedule

- **GIVEN** at `2026-12-07T10:00:00Z` a draft for Monday to Friday from `2026-12-07` to `2026-12-18` with trips
  departing at `07:15` and `23:30`, and no other schedule on the line
- **WHEN** staff send `POST /api/v1/admin/schedules/{schedule_id}/publication`
- **THEN** core answers `200` with status `published`
- **AND** the line has 19 new `scheduled` trips: `23:30` on each of the 10 weekdays, and `07:15` on the 9
  weekdays after today, because today's `07:15` run has already departed.

#### Scenario: Window that started in the past

- **WHEN** at `2026-12-07T10:00:00Z` staff publish a draft whose window runs from `2026-12-01` to `2026-12-18`
- **THEN** core generates no trip for service days before `2026-12-07`.

#### Scenario: Window entirely in the past

- **WHEN** at `2026-12-07T10:00:00Z` staff publish a draft whose window ends on `2026-12-06`
- **THEN** core answers `422` with error code `INVALID_SCHEDULE`
- **AND** the schedule stays a draft and no trip or event is written.

#### Scenario: Trip generated across a daylight-saving change

- **WHEN** staff publish a schedule for Sundays that includes `2027-03-28`, with a trip departing at `00:30` on a
  line with `travel_minutes` `0`, `45`, `120`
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
and generate its missing ones.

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

### Requirement: Staff withdraw schedules

Core SHALL let staff withdraw a schedule. Withdrawing a published schedule SHALL withdraw its trips that have not
started and reconcile its days. Withdrawing a draft SHALL discard it without any event. A withdrawn schedule SHALL
never be published again. Repeating a withdrawal SHALL answer `200` with its current state and change nothing.

Implements: FR-NET-04, FR-NET-07, NFR-COM-06, NFR-SEC-01

#### Scenario: Withdraw a published schedule

- **WHEN** staff send `POST /api/v1/admin/schedules/{schedule_id}/withdrawal` for a published schedule with trips
  that have run, one trip running and trips still to come
- **THEN** core answers `200` with status `withdrawn`
- **AND** the trips still to come become `withdrawn`, and the trips that ran or are running are unchanged.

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
travel times when it reinstates the trip, keeping its `trip_id` and capacity.

Implements: FR-NET-03, FR-NET-07

#### Scenario: Line edited while a trip was withdrawn

- **GIVEN** a base trip of `2026-12-24` withdrawn by a holiday override, after which staff added stop `D` to the
  line
- **WHEN** staff withdraw the holiday override
- **THEN** the base trip is `scheduled` again with the same `trip_id` and capacity, and serves `D` at the time the
  line's travel times give.

### Requirement: A line edit recomputes the trips that have not started

Core SHALL, when staff change a line's stops or travel times, recompute in the same transaction every `scheduled`
trip of the line whose first stop's `expected_at` is after now, keeping its `trip_id` and capacity. Trips that
have started or ended, and withdrawn or cancelled trips, SHALL be unchanged.

Implements: FR-NET-03, FR-NET-07, NFR-DAT-03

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
