# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
