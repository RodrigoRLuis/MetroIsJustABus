# Spec Delta

## ADDED Requirements

### Requirement: Core projects the trips the window has not generated yet

With `include_projected=true`, `GET /api/v1/trips` SHALL list, for each requested day from today in Lisbon, the
trips the rolling generation has not stored yet: one projected trip, without `trip_id`, per template trip of the
winning schedule with no stored trip that day and a first stop after now, with the effects of covering
disruptions. Without the parameter the list SHALL be unchanged.

Implements: FR-INF-04, FR-INF-05, FR-INF-07, FR-DIS-04, FR-DIS-05, NFR-COM-08

#### Scenario: Trips of days after the window

- **GIVEN** at `2026-12-10T12:00:00Z` the window of line `3` ends on `2026-12-16`, and its published schedule has
  60 template trips a day
- **WHEN** a client requests `GET /api/v1/trips?line_id=<3>&service_day_from=2026-12-15&service_day_to=2026-12-18&include_projected=true`
- **THEN** core returns the stored trips of `2026-12-15` and `2026-12-16`
- **AND** 60 projected trips for each of `2026-12-17` and `2026-12-18`, each with `projected` `true`, the
  `schedule_id` and `schedule_trip_id` of its template trip, its `capacity`, `status` and `stops`, and no
  `trip_id` or `updated_at`.

#### Scenario: Without the parameter

- **WHEN** a client requests the same list without `include_projected`
- **THEN** core returns only the stored trips of `2026-12-15` and `2026-12-16`, as before this change.

#### Scenario: A day that has entered the window but is not generated yet

- **GIVEN** a published schedule of line `3` with 60 template trips a day, and the rolling generation last ran at
  `2026-12-09T23:10:00Z`, so trips are stored up to `2026-12-15`
- **WHEN** at `2026-12-10T00:20:00Z`, before the next run, a client requests trips of line `3` for `2026-12-16`
  with `include_projected=true`
- **THEN** core returns 60 projected trips for `2026-12-16`
- **AND** after the next run the same request returns the 60 stored trips of `2026-12-16` and no projected trip.

#### Scenario: The worker is down for days

- **GIVEN** core's worker stopped at `2026-12-10T10:00:00Z`, when the trips of line `3` were stored up to
  `2026-12-16`
- **WHEN** at `2026-12-12T10:00:00Z` a client requests `2026-12-12` to `2026-12-20` with `include_projected=true`
- **THEN** core returns the stored trips of `2026-12-12` to `2026-12-16`, then the projected trips of `2026-12-17`
  to `2026-12-20`.

#### Scenario: Today was never generated

- **GIVEN** core's worker has been stopped for more than 6 days, so no trip of today `2026-12-17` is stored, and
  the winning schedule has runs departing at `08:00` and `18:00`
- **WHEN** at `2026-12-17T13:00:00Z` a client requests `2026-12-17` with `include_projected=true`
- **THEN** core returns the `18:00` run as a projected trip and leaves out the `08:00` run, which has departed.

#### Scenario: Projected trip inside a cancellation

- **GIVEN** a cancellation of line `3` for `2026-12-24`
- **WHEN** a client requests projected trips of line `3` for `2026-12-24` on `2026-12-10`
- **THEN** each projected trip of that day has status `cancelled`.

#### Scenario: Projected trip inside a diversion

- **GIVEN** a diversion of line `3` with `Santos` not served and `Cais do Sodré` as alternative on `2026-12-22`
- **WHEN** a client requests projected trips of line `3` for `2026-12-22`
- **THEN** each projected trip scheduled at `Santos` in the diversion's window has `Santos` `not_served` with
  alternative `Cais do Sodré`.

#### Scenario: Projected trip across a daylight-saving change and past midnight

- **GIVEN** a published Sunday schedule with a trip departing at `00:30` on a line with `travel_minutes` `0`,
  `45`, `120`, and another departing at `23:30`
- **WHEN** a client requests projected trips for `2027-03-28` on `2027-03-10`
- **THEN** the `00:30` trip has `scheduled_at` `2027-03-28T00:30:00Z`, `2027-03-28T01:00:00Z` and
  `2027-03-28T01:30:00Z`
- **AND** the `23:30` trip has `service_day` `2027-03-28` and stop times `23:30`, `24:15` and `25:30`.

#### Scenario: An override after the window

- **GIVEN** a base schedule and a holiday schedule of priority `1` for `2027-01-20` only, both published
- **WHEN** a client requests projected trips for `2027-01-20`
- **THEN** only the holiday schedule's trips are projected for that day.

#### Scenario: The projection matches the generated trips

- **GIVEN** projected trips of `2026-12-20` returned on `2026-12-10`
- **WHEN** `2026-12-20` enters the window with the same schedules, line stops and disruptions
- **THEN** the generated trips have the same template trips, status, capacity and stop times as the projected ones.

#### Scenario: Days without a winning schedule

- **WHEN** a client requests projected trips for days that no published schedule covers, or of a deactivated line
- **THEN** no projected trip is returned for them.

#### Scenario: Projected trips at a stop

- **GIVEN** stop `Rato` is on active lines `3` and `7`
- **WHEN** a client requests `stop_id` `Rato` with `include_projected=true` for a day after the window
- **THEN** core returns the projected trips of lines `3` and `7` for that day, each with a stop time at `Rato`.

### Requirement: Projected trips are paged after the stored trips

When projected trips are requested, `GET /api/v1/trips` SHALL return the stored trips in their usual order and
then the projected trips ordered by service day, departure from the first stop, line and template trip, through
the same opaque cursor and `limit`. No response SHALL list a template trip and day both stored and projected. It
SHALL refuse `include_projected` without `service_day_to` or together with `updated_since`.

Implements: FR-INF-05, NFR-COM-03, NFR-PRF-01

#### Scenario: Paging through stored and projected trips

- **WHEN** a client follows every `next_cursor` of a list with `include_projected=true` and `limit` `50`
- **THEN** it receives every stored trip of the range's days within the window once, then every projected trip
  once
- **AND** no page holds more than 50 items.

#### Scenario: Unbounded or catch-up request

- **WHEN** a client sends `include_projected=true` without `service_day_to`, or together with `updated_since`, or
  with a value other than `true` or `false`
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: A schedule changes while a client pages

- **WHEN** staff publish or withdraw a schedule of the line while a client is paging through its projected trips
- **THEN** the later pages are computed from the schedules published at the time of each page
- **AND** every page still answers `200` with items in the documented order.

#### Scenario: The rolling generation runs while a client pages

- **WHEN** the rolling generation stores the trips of a day while a client pages through that day with
  `include_projected=true`
- **THEN** every page answers `200` with items in the documented order, and no response lists a template trip and
  day both as a stored and as a projected trip
- **AND** a trip stored after the client read the stored pages may be missing from the later projected pages, and
  the next request lists it.

#### Scenario: Database unavailable while projecting

- **WHEN** core's database cannot be reached, or a statement exceeds core's statement timeout, while a page of
  projected trips is computed
- **THEN** core answers `503 DEPENDENCY_UNAVAILABLE` with the request's `correlation_id` instead of a late `200`.

#### Scenario: Projected page within the consultation budget

- **WHEN** the database holds the nominal volume and `make test-performance` requests 31 days of projected trips
  of one line with `limit` `100`
- **THEN** it reports the 95th-percentile time of that read, and exits non-zero if it is above 200 ms.

## MODIFIED Requirements

### Requirement: Schedules and trip times in Lisbon time

The web application SHALL show a line's schedule for a selected date, defaulting to today's date in `Europe/Lisbon`, with its trips ordered by departure, and the trips of that line on that date. For each trip it SHALL show the scheduled and expected time at each stop. All times SHALL be shown in `Europe/Lisbon`, and a time after midnight SHALL be marked as the next day relative to the trip's service day.
Implements: FR-INF-04, FR-INF-05, NFR-DAT-03

#### Scenario: Passenger views the schedule for a date

- **WHEN** a passenger opens a line and then picks another date
- **THEN** the client calls `GET /api/v1/lines/{line_id}/timetable?date=<date>` and `GET /api/v1/trips?line_id=<line_id>&service_day_from=<date>&service_day_to=<date>&include_projected=true` for today's Lisbon date and again for the picked date, and shows each template trip's local times per stop, ordered by the time at the first stop whatever order core returns them in

#### Scenario: Passenger views the trips of a date

- **WHEN** the trips of the date are listed
- **THEN** each trip is labelled and ordered by its scheduled departure from the first stop, a later expected time is shown beside it only when the trip runs, and when the schedule has trips but core returns none for the date, the section says that live trip information is not available yet

#### Scenario: Passenger views projected trips of a later date

- **WHEN** core returns trips with `projected` `true` for the picked date, which is after the rolling window or a
  day of the window that core has not generated yet
- **THEN** each is listed with its scheduled times and status, marked as planned, without a link to a trip page, and with the disruptions of its line or stops highlighted

#### Scenario: Schedule cannot be loaded

- **WHEN** `GET /api/v1/lines/{line_id}/timetable` fails with `503` twice
- **THEN** the schedule section shows that network information is temporarily unavailable with the `correlation_id` and a retry action, and the line's stops are still shown

#### Scenario: Passenger views the expected time at each stop of a trip

- **WHEN** a passenger opens a trip
- **THEN** the screen shows each stop with its scheduled time and its expected time, and states the largest delay in minutes when expected times are later than scheduled

#### Scenario: Trip runs past midnight

- **WHEN** a schedule time is `24:35`, or a trip of service day `2026-10-24` reaches a stop at `2026-10-24T23:35:00Z`
- **THEN** the time is shown as `00:35 (next day)`

#### Scenario: Times across a daylight-saving change

- **WHEN** a trip on `2026-10-25` reaches stops at `00:30Z` and `02:10Z`, either side of the clock change at `01:00Z`
- **THEN** the times are shown as `01:30` and `02:10`
