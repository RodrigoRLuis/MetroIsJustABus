# Spec Delta

## MODIFIED Requirements

### Requirement: Publishing a schedule generates its trips

Core SHALL, on publication, generate one `scheduled` trip for each template trip on each day of the window that
the schedule wins, with a random `trip_id`, the template's capacity and computed stop times. Core SHALL not
generate trips for days before today in Lisbon, nor for runs that departed before now. Each generated trip
SHALL carry the effects of the disruptions that cover it, so it may be generated `cancelled` or with stops not
served.

Implements: FR-NET-03, FR-NET-04, FR-OCC-01, NFR-DAT-03, FR-DIS-04, FR-DIS-05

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

#### Scenario: Trip generated inside a registered cancellation

- **GIVEN** a cancellation of line `3` from `2026-12-10T14:00:00Z` to `2026-12-10T16:00:00Z`, registered before
  any trip of that day existed
- **WHEN** staff publish a schedule of line `3` with a trip departing at `14:20` on `2026-12-10`
- **THEN** that trip is generated `cancelled`, and the cancellation's `trip_ids` include it.

#### Scenario: Trip generated inside a registered diversion

- **GIVEN** a diversion of line `3` with `Santos` not served and `Cais do Sodré` as alternative for a window
- **WHEN** staff publish a schedule of line `3` whose trips are scheduled at `Santos` inside that window
- **THEN** those trips are generated with `Santos` `not_served` and alternative `Cais do Sodré`.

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

### Requirement: Each schedule and trip change writes its events

Core SHALL write, in the change's transaction, one `core.schedule.published` or `core.schedule.withdrawn` per
published or withdrawn schedule, and one trip snapshot event per changed trip: `core.trip.scheduled` when
generated or recomputed, `core.trip.withdrawn`, `core.trip.reinstated`, or `core.trip.updated` for a capacity.
A generated or recomputed trip's event SHALL carry its snapshot with disruption effects applied. Requests that
change nothing SHALL write none.

Implements: FR-NET-06, NFR-REL-02, FR-DIS-06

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

#### Scenario: Trip generated cancelled

- **WHEN** staff publish a schedule that generates a trip inside a registered cancellation
- **THEN** the outbox holds one `core.trip.scheduled` for that trip whose snapshot has status `cancelled`.
