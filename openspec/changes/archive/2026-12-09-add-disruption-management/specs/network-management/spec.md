# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
