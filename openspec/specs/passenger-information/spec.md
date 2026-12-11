# passenger-information Specification

## Purpose

Lets passengers consult the bus network without an account: lines and their stops, stops and the lines serving them, a line's schedule for a date, trips with the expected time at each stop, next departures at a stop, and active and upcoming disruptions, which are highlighted wherever an affected line, stop or trip is shown.

## Requirements

### Requirement: Network consultation without an account

The web application SHALL list the active lines, show a line's stops in sequence order, let passengers search stops by name and show the lines serving a stop, using core's consultation reads without an account and without sending a token. Screen text SHALL come from the `en`/`pt` translation files, and the screens SHALL be usable on phone-width screens.
Implements: FR-INF-01, FR-INF-02, FR-INF-03, FR-INF-09, NFR-USA-01, NFR-USA-04

#### Scenario: Passenger lists lines without signing in

- **WHEN** a passenger with no session opens the lines screen
- **THEN** the client calls `GET /api/v1/lines` without an `Authorization` header and lists each line's code and name, linking to the line

#### Scenario: Passenger sees a line's stops in order

- **WHEN** a passenger opens a line
- **THEN** the screen lists the line's stops ordered by `sequence`, each linking to the stop

#### Scenario: Passenger searches stops and sees the lines serving one

- **WHEN** a passenger searches for part of a stop name and opens a result
- **THEN** the client calls `GET /api/v1/stops?name=<text>`, lists the matching stops, and the stop screen lists the lines in its `line_ids`

#### Scenario: Unknown line, stop or trip

- **WHEN** core answers `404` with `LINE_NOT_FOUND`, `STOP_NOT_FOUND` or `TRIP_NOT_FOUND`, or `400` with `VALIDATION_ERROR` for the malformed id of the line, stop or trip being opened
- **THEN** the screen says the line, stop or trip does not exist and offers no retry

#### Scenario: Rejected query value

- **WHEN** core answers `400` with `VALIDATION_ERROR` to another read, such as the timetable for a date it rejects
- **THEN** that section says the request was not accepted, without saying that the line does not exist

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

### Requirement: Next departures at a stop

The web application SHALL show the next departures at a stop across all lines serving it, ordered as core returns them, with each departure's line, expected time, scheduled time when it is later, and cancelled or not-served state. The passenger SHALL be able to refresh the departures manually.
Implements: FR-INF-06, FR-INF-07

#### Scenario: Passenger views next departures

- **WHEN** a passenger opens a stop
- **THEN** the client calls `GET /api/v1/stops/{stop_id}/departures?limit=10` and lists each departure's line code and expected time, marks cancelled departures, and shows the scheduled time beside a late one

#### Scenario: Passenger refreshes departures

- **WHEN** the passenger chooses refresh
- **THEN** the client requests the departures again without reloading the page

#### Scenario: Departures cannot be loaded

- **WHEN** `GET /api/v1/stops/{stop_id}/departures` fails with `503` twice
- **THEN** the departures section shows that network information is temporarily unavailable with the `correlation_id` and a retry action, and the stop and the lines serving it are still shown

### Requirement: Disruptions consulted by line or stop

The web application SHALL list active and upcoming disruptions, filtered by line, by stop or by both through `GET /api/v1/disruptions`, with each disruption's type, status, description and window in Lisbon time.
Implements: FR-INF-08, NFR-DAT-03

#### Scenario: Passenger filters disruptions by line and stop

- **WHEN** a passenger picks a line, a stop, or both on the disruptions screen
- **THEN** the client calls `GET /api/v1/disruptions` with `line_id`, `stop_id`, or both, and lists only the active and planned disruptions returned

#### Scenario: Disruptions cannot be loaded

- **WHEN** `GET /api/v1/disruptions` fails with `503` twice on the disruptions screen, or the lines or stops for its filters cannot be loaded
- **THEN** the screen shows that network information is temporarily unavailable with the `correlation_id` and a retry action, and the parts that loaded stay usable

### Requirement: Disruptions highlighted where they apply

The web application SHALL highlight every shown line, stop or trip, including the stop rows of a schedule or trip and each departure by its trip or line, that an active or planned disruption's `line_ids`, `stop_ids` or `trip_ids` contains, with a text badge that does not rely on colour alone. It SHALL show cancelled, withdrawn, delayed and diverted trips, and stops not served with their alternative stop.
Implements: FR-INF-07, NFR-USA-02

#### Scenario: Affected items are highlighted

- **WHEN** a screen shows a line, stop or trip that an active or planned disruption covers
- **THEN** the item carries a badge naming the disruption types, "Disruption" when one is active and "Planned disruption" otherwise, and unaffected items carry none

#### Scenario: Schedule shows its disruption notices

- **WHEN** the timetable for a date returns `notices`
- **THEN** each active or planned notice is shown with its type, status, description and window above the schedule, and resolved or withdrawn notices are not shown

#### Scenario: Cancelled and diverted trips

- **WHEN** a trip's `status` is `cancelled` or `withdrawn`, or a stop has `not_served` true
- **THEN** the trip is marked cancelled or not running with no expected times, and the stop is marked not served with its alternative stop when there is one

### Requirement: Consultation keeps working when a read fails

The web application SHALL handle a failed consultation read without failing the whole screen. After the client's one automatic retry, it SHALL show a translated message with the `correlation_id` and a retry action. When only the disruption read fails, the screen SHALL still show its lines, stops and trips, and state that affected items may not be marked.
Implements: NFR-AVL-03, NFR-COM-05, FR-INF-07

#### Scenario: Core is unavailable

- **WHEN** `GET /api/v1/lines` fails with `503` (`DEPENDENCY_UNAVAILABLE`) twice, with `502` or `504` from the gateway twice, or times out (`REQUEST_TIMEOUT`) twice
- **THEN** the screen shows that network information is temporarily unavailable with the `correlation_id`, and the retry action loads the lines once core answers

#### Scenario: Stop names are unavailable

- **WHEN** a line or trip loads but `GET /api/v1/stops` fails with `503` twice
- **THEN** the stops read "Stop name unavailable" rather than "Stop no longer in service", with the error and a retry action that loads the names

#### Scenario: Disruption information is unavailable

- **WHEN** `GET /api/v1/disruptions` fails while the other reads succeed
- **THEN** the lines and stops are shown without badges, with a notice that disruption information is unavailable and a retry action

### Requirement: Schedule rows named by their own stop

The web application SHALL name each row of a line's schedule by the `stop_id` of that row's template stop times, ordering the rows by `sequence`, and SHALL NOT use the line's current stop sequence to name them.
Implements: FR-INF-04, FR-INF-05

#### Scenario: Rows follow the timetable's stops

- **WHEN** the timetable for a date returns template stop times with `sequence` and `stop_id`
- **THEN** each row shows the name of its `stop_id`, in `sequence` order, with the disruption highlight of that stop

#### Scenario: Line changed between the two reads

- **WHEN** the line read returns a different stop at a `sequence` than the timetable, or no stop at that `sequence`
- **THEN** the row is still named by the timetable's `stop_id`, never by the line read and never as `#<sequence>`

#### Scenario: Stop visited twice

- **WHEN** a circular or out-and-back line has the same `stop_id` at two sequences
- **THEN** the schedule shows two rows named after that stop, each with its own times

#### Scenario: Stop names are unavailable in the schedule

- **WHEN** the timetable loads but `GET /api/v1/stops` fails with `503` twice
- **THEN** each row reads "Stop name unavailable" rather than "Stop no longer in service", and the times are still shown

### Requirement: Core serves lines without an account

Core SHALL answer `GET /api/v1/lines` with the active lines ordered by code, and `GET /api/v1/lines/{line_id}` with a line and its stops ordered by sequence, each with its `travel_minutes`, to any caller with or without a token. A deactivated line SHALL still be readable by id, with `status: deactivated`, and SHALL NOT be listed.

Implements: FR-INF-01, FR-INF-02, FR-INF-09

#### Scenario: Anonymous caller lists lines

- **WHEN** a request without an `Authorization` header calls `GET /api/v1/lines`, and active lines `15E`, `3`
  and `28` and deactivated line `12` exist
- **THEN** core answers `200` with lines `15E`, `28` and `3` in code order, without line `12`
- **AND** the body validates against the LineList schema.

#### Scenario: Token sent to a public read is ignored

- **WHEN** a request with an expired or malformed bearer token calls `GET /api/v1/lines`
- **THEN** core answers `200` with the same lines as for an anonymous caller, not `401`.

#### Scenario: Line with its ordered stops

- **WHEN** a caller requests `GET /api/v1/lines/{line_id}` for a line whose stops are `Cais do Sodré`, `Santos`
  and `Belém` with travel minutes `0`, `4` and `11`
- **THEN** core answers `200` with the three stops at sequences `1`, `2` and `3` in that order, each with its
  `stop_id` and `travel_minutes`.

#### Scenario: Deactivated line read by id

- **WHEN** a caller requests a deactivated line by its id
- **THEN** core answers `200` with the line, its stops and `status: deactivated`.

#### Scenario: Unknown or malformed line id

- **WHEN** a caller requests `GET /api/v1/lines/{line_id}` with a UUID that names no line, or with `abc`
- **THEN** core answers `404 LINE_NOT_FOUND` for the UUID and `400 VALIDATION_ERROR` for `abc`, each with the
  request's `correlation_id`.

### Requirement: Core serves stops and the lines serving them without an account

Core SHALL answer `GET /api/v1/stops` with the active stops ordered by name, optionally only those whose name contains `name` ignoring case, and `GET /api/v1/stops/{stop_id}` with a stop and the ids of the active lines whose sequence contains it, to any caller. A deactivated stop SHALL still be readable by id, with `status: deactivated`, and SHALL NOT be listed.

Implements: FR-INF-03, FR-INF-09

#### Scenario: Anonymous caller searches stops by name

- **WHEN** a request without a token calls `GET /api/v1/stops?name=CAIS`, and active stops `Cais do Sodré`,
  `Cais do Ginjal` and `Santos` and deactivated stop `Cais Velho` exist
- **THEN** core answers `200` with `Cais do Ginjal` and `Cais do Sodré` in name order, and without `Santos` or
  `Cais Velho`.

#### Scenario: Search text is matched literally

- **WHEN** a caller searches with `name=%` or `name=_`
- **THEN** core answers `200` with only the active stops whose name contains that character, not every stop.

#### Scenario: Rejected search text

- **WHEN** a caller sends `name=` (empty) or a `name` longer than 200 characters
- **THEN** core answers `400 VALIDATION_ERROR`.

#### Scenario: Stop with the active lines serving it

- **WHEN** a caller requests a stop served by active lines `3` and `15E` and by deactivated line `12`
- **THEN** core answers `200` with the stop and `line_ids` holding the ids of lines `3` and `15E` only
- **AND** the body validates against the StopDetail schema.

#### Scenario: Deactivated stop read by id

- **WHEN** a caller requests a deactivated stop by its id
- **THEN** core answers `200` with `status: deactivated` and `line_ids` empty.

#### Scenario: Unknown or malformed stop id

- **WHEN** a caller requests `GET /api/v1/stops/{stop_id}` with a UUID that names no stop, or with `abc`
- **THEN** core answers `404 STOP_NOT_FOUND` for the UUID and `400 VALIDATION_ERROR` for `abc`.

### Requirement: Core serves the planned timetable of a line for a date

Core SHALL answer `GET /api/v1/lines/{line_id}/timetable?date=` with the template trips of the published schedule that applies to the line on that date, the one with the highest priority, ordered by departure, each with the local time at every stop of the line's current sequence. Local times SHALL be the service day's wall-clock times and can pass `24:00`. No token is needed.

Implements: FR-INF-04, FR-INF-05, FR-INF-09, NFR-DAT-03

#### Scenario: Highest-priority schedule applies

- **WHEN** a line has a published weekday schedule of priority `0` with departures `07:15` and `08:15`, and a
  published schedule of priority `10` for `2026-12-08` only with departure `09:00`, and a caller requests the
  timetable for `2026-12-07` and for `2026-12-08` without a token
- **THEN** core answers `200` for `2026-12-07` with the priority-0 `schedule_id` and two trips departing `07:15`
  and `08:15`, and for `2026-12-08` with the priority-10 `schedule_id` and one trip departing `09:00`
- **AND** each body validates against the Timetable schema.

#### Scenario: Stop times follow the line's current travel times

- **WHEN** the line's travel times are `0`, `4` and `11` minutes and a template trip departs at `07:15`
- **THEN** that trip's `stop_times` are `07:15`, `07:19` and `07:26` at sequences `1`, `2` and `3`, each with its
  `stop_id`.

#### Scenario: No schedule applies

- **WHEN** the date is outside every published schedule's window or days, or only draft or withdrawn schedules
  cover it
- **THEN** core answers `200` with `schedule_id` `null` and `trips` empty.

#### Scenario: Trip runs past midnight

- **WHEN** a template trip departs at `23:50` and the line's last stop is `45` minutes from its first
- **THEN** the trip's last stop time is `24:35`, on the requested service day.

#### Scenario: Timetable on a daylight-saving day

- **WHEN** the timetable is requested for `2026-10-25` (clocks go back at `02:00`) or `2027-03-28` (clocks go
  forward at `01:00`), with template trips departing at `00:50` and `01:30`
- **THEN** the trips are listed with local times `00:50` and `01:30` on both dates, exactly as on any other
  day, without being shifted or dropped.

#### Scenario: Deactivated line

- **WHEN** a caller requests the timetable of a deactivated line
- **THEN** core answers `200` with `schedule_id` `null`, `trips` empty and `notices` empty.

#### Scenario: Unknown line or rejected date

- **WHEN** the line id names no line, the line id is malformed, or `date` is missing or not a valid
  `YYYY-MM-DD` date such as `2026-02-30`
- **THEN** core answers `404 LINE_NOT_FOUND` for the unknown line and `400 VALIDATION_ERROR` otherwise.

### Requirement: Core lists disruption notices in the timetable

The timetable's `notices` SHALL hold, ordered by `starts_at`, every disruption of the line that is not withdrawn and whose effective window, from `starts_at` to the earlier of `ends_at` and `resolved_at`, overlaps the Lisbon calendar day of the date, or that names a trip of the line on that service day. Each notice carries its derived status.

Implements: FR-INF-07, NFR-DAT-03

#### Scenario: Disruption during the day

- **WHEN** a disruption of the line runs from `2026-12-07T06:00:00Z` to `2026-12-07T20:00:00Z`
- **THEN** it is a notice of the timetable for `2026-12-07` and not of `2026-12-06` or `2026-12-08`.

#### Scenario: Trip of the service day past midnight

- **WHEN** a cancellation names the line's trip of service day `2026-12-07` that departs at `24:35`, with a
  window from `2026-12-08T00:30:00Z` to `2026-12-08T01:00:00Z`
- **THEN** it is a notice of the timetable for `2026-12-07` through the trip, and of `2026-12-08` through the
  window.

#### Scenario: Next day's disruption is not a notice

- **WHEN** a disruption of the line starts at `2026-12-08T06:00:00Z` and names no trip of `2026-12-07`
- **THEN** it is not a notice of the timetable for `2026-12-07`.

#### Scenario: Day bounds on daylight-saving days

- **WHEN** a disruption of the line runs from `2026-10-25T23:30:00Z` to `2026-10-26T00:30:00Z`, and another
  from `2027-03-28T23:00:00Z` to `2027-03-28T23:30:00Z`
- **THEN** the first is a notice of `2026-10-25`, whose Lisbon day lasts 25 hours until `2026-10-26T00:00:00Z`,
  and the second is not a notice of `2027-03-28`, whose Lisbon day lasts 23 hours and ends at
  `2027-03-28T23:00:00Z`.

#### Scenario: Resolved and withdrawn disruptions

- **WHEN** a disruption of the line started at `2026-12-06T20:00:00Z` with no end and was resolved at
  `2026-12-06T23:30:00Z`, and another covering `2026-12-07` was withdrawn
- **THEN** the resolved one is a notice of `2026-12-06` with status `resolved` and not of `2026-12-07`, and the
  withdrawn one is a notice of neither date.

#### Scenario: Other lines' disruptions

- **WHEN** a disruption covers `2026-12-07` but its lines do not include the requested line
- **THEN** it is not a notice of that line's timetable.

### Requirement: Core serves the next departures at a stop

Core SHALL answer `GET /api/v1/stops/{stop_id}/departures` with the stop times at that stop whose `expected_at` is at or after `from`, by default now, of scheduled and cancelled trips across all lines, ordered by `expected_at` then `trip_id`, at most `limit` of them (default 10, maximum 50). A trip's last stop SHALL NOT be a departure. Withdrawn trips SHALL NOT be listed. No token is needed.

Implements: FR-INF-06, FR-INF-07, FR-INF-09, NFR-DAT-03

#### Scenario: Departures across lines

- **WHEN** at `2026-12-07T08:00:00Z` a caller without a token requests the departures of a stop that a trip of
  line `3` reaches at `08:10Z` and a trip of line `15E` at `08:05Z`
- **THEN** core answers `200` with the `15E` departure first and the line `3` departure second, each with its
  `trip_id`, `line_id`, `sequence`, `local_time`, `scheduled_at` and `expected_at`
- **AND** the body validates against the DepartureList schema.

#### Scenario: Delayed trip is ordered by its expected time

- **WHEN** a trip is scheduled at the stop at `07:58Z` but expected at `08:12Z`, and the departures are
  requested at `08:00Z`
- **THEN** the trip is listed with `scheduled_at` `07:58Z` and `expected_at` `08:12Z`, after departures expected
  before `08:12Z`.

#### Scenario: Departures already gone are not listed

- **WHEN** a stop time at the stop is expected at `07:59Z` and the departures are requested at `08:00Z` without
  `from`
- **THEN** that stop time is not listed.

#### Scenario: Cancelled, withdrawn and not served

- **WHEN** a cancelled trip, a withdrawn trip, and a scheduled trip whose stop is not served with an alternative
  stop all reach the stop after now
- **THEN** the cancelled trip is listed with `status: cancelled`, the withdrawn trip is not listed, and the other
  trip is listed with `not_served: true` and its `alternative_stop_id`.

#### Scenario: Last stop of a trip

- **WHEN** the stop is the last stop of one trip and an intermediate stop of another
- **THEN** only the other trip is listed.

#### Scenario: Limit and from

- **WHEN** fifteen departures follow and a caller sends no `limit`, then `limit=3`, then
  `from=2026-12-07T09:00:00Z`
- **THEN** core answers with the first ten, then the first three, then those expected at or after `09:00Z`.

#### Scenario: Rejected query values

- **WHEN** a caller sends `limit=0`, `limit=51`, `limit=ten`, or a `from` without a time zone such as
  `2026-12-07T09:00:00`
- **THEN** core answers `400 VALIDATION_ERROR`.

#### Scenario: Trip past midnight

- **WHEN** a trip of service day `2026-12-07` reaches the stop at `24:35` local, stored as
  `2026-12-08T00:35:00Z`, and the departures are requested from `2026-12-08T00:00:00Z`
- **THEN** it is listed with `local_time` `24:35` and `expected_at` `2026-12-08T00:35:00Z`.

#### Scenario: Departures across a daylight-saving change

- **WHEN** on `2026-10-25` trips reach the stop at `00:30Z` (local `01:30`, before clocks go back) and `02:10Z`
  (local `02:10`), and on `2027-03-28` a trip planned at local `01:15`, inside the hour that does not exist,
  reaches it at `01:00Z`
- **THEN** each is listed with its stored instant and local time, ordered by instant, and the instants are not
  shifted by the change.

#### Scenario: Deactivated, unknown or malformed stop

- **WHEN** a caller requests the departures of a deactivated stop, of a UUID that names no stop, or of `abc`
- **THEN** core answers `200` with `items` empty for the deactivated stop, `404 STOP_NOT_FOUND` for the unknown
  one and `400 VALIDATION_ERROR` for `abc`.

### Requirement: Core lists active and planned disruptions by line or stop

Core SHALL answer `GET /api/v1/disruptions` with the active and planned disruptions ordered by `starts_at`, to any caller. With `line_id`, only those whose lines contain it. With `stop_id`, those whose stops contain it, and those that name no stops and whose lines contain an active line serving the stop. With both, those matching both. Status SHALL be derived as the Disruption schema states.

Implements: FR-INF-08, FR-INF-07, FR-INF-09

#### Scenario: Only active and planned disruptions

- **WHEN** at `2026-12-07T08:00:00Z` a caller without a token lists disruptions, and there is one that started at
  `07:00Z` with no end, one that starts at `10:00Z`, one resolved by staff, one withdrawn by staff and one whose
  window ended at `07:30Z`
- **THEN** core answers `200` with the first with status `active` and the second with status `planned`, in that
  order, and none of the others
- **AND** the body validates against the DisruptionList schema.

#### Scenario: Filtered by line

- **WHEN** a caller sends `line_id` of line `3`, and one disruption covers lines `3` and `15E` and another only
  line `15E`
- **THEN** only the first is listed.

#### Scenario: Diversion reaches only the stops it names

- **WHEN** a diversion of line `3` names stop `Santos` as not served, line `3` also serves `Cais do Sodré`, and a
  caller filters by `stop_id` of `Santos` and then of `Cais do Sodré`
- **THEN** the diversion is listed for `Santos` and not for `Cais do Sodré`.

#### Scenario: Line-wide disruption reaches every stop of the line

- **WHEN** a cancellation of line `3` names no stops and a caller filters by `stop_id` of `Cais do Sodré`, a stop
  of line `3`
- **THEN** the cancellation is listed.

#### Scenario: Line-wide disruption of a line not serving the stop

- **WHEN** a cancellation of line `15E` names no stops and a caller filters by a stop that only line `3` serves
- **THEN** the cancellation is not listed.

#### Scenario: Filtered by line and stop

- **WHEN** a caller sends both `line_id` of line `3` and `stop_id` of `Santos`
- **THEN** only disruptions that match the line filter and the stop filter are listed.

#### Scenario: Unknown or malformed filter

- **WHEN** a caller sends a `line_id` or `stop_id` that is a UUID naming nothing, or one that is not a UUID
- **THEN** core answers `200` with `items` empty for the unknown UUID and `400 VALIDATION_ERROR` for the
  malformed value.

### Requirement: Core answers consultation reads within the consultation budget

Each consultation read SHALL answer within 500 ms at the 95th percentile under nominal load: about 20 lines of 25 stops, a 90-day schedule of about 100k trips, and 10 concurrent clients. The automated verification SHALL hold each read to 200 ms, the web's per-attempt consultation timeout. When the database is unreachable or too slow, the read SHALL fail fast with `503` rather than answer late.

Implements: NFR-PRF-01, NFR-PRF-05

#### Scenario: Reads use their indexes at nominal volume

- **WHEN** the database holds the nominal volume and the departures, timetable, notice and disruption queries
  are explained
- **THEN** none of them scans `trips` or `trip_stop_times` sequentially.

#### Scenario: Load test at nominal load

- **WHEN** `make test-performance` runs 10 concurrent clients against the seven reads on the compose stack
  seeded with the nominal volume
- **THEN** it reports the 95th-percentile time of each read, and exits non-zero if any is above 200 ms.

#### Scenario: Database unreachable

- **WHEN** core's database cannot be reached during any of the seven reads
- **THEN** core answers `503 DEPENDENCY_UNAVAILABLE` with the request's `correlation_id`.

#### Scenario: Query exceeds its time budget

- **WHEN** a consultation query runs longer than core's statement timeout
- **THEN** core cancels it and answers `503 DEPENDENCY_UNAVAILABLE` instead of a late `200`.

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

### Requirement: Lines and stops on separate tabs

The web application SHALL show the line list and the stop list as two tabs of the Lines & Stops screen, linked at `/lines` and `/stops` in equal halves spanning the content column, marking the open tab as the current page and reading stops only on the Stops tab.
Implements: FR-INF-01, FR-INF-03, NFR-USA-01

#### Scenario: Passenger switches to the Stops tab

- **WHEN** a passenger opens Lines & Stops and selects the Stops tab
- **THEN** the address becomes `/stops`, the Stops tab is marked as the current page, and the stop search and list are shown without the line list

#### Scenario: Stops read only on their tab

- **WHEN** a passenger opens `/lines`
- **THEN** the client reads the lines and does not call `GET /api/v1/stops`

#### Scenario: Primary navigation stays on Lines & Stops

- **WHEN** a passenger is on `/stops` or on a line, stop or trip screen
- **THEN** the primary navigation's Lines & Stops link is highlighted

### Requirement: Line and stop lists as tables

The web application SHALL show the lines (Code, Line, Disruptions) and the stops (Stop, Disruptions) as tables, the name linking to the item's screen, a note of the disruptions affecting the item, a stop's including its lines', naming the types and starting "Planned:" when none is active, and rows of one height, with no link to the disruptions screen.
Implements: FR-INF-01, FR-INF-03, FR-INF-07, NFR-USA-01, NFR-USA-02

#### Scenario: Passenger opens the Lines tab

- **WHEN** a passenger opens `/lines`
- **THEN** each line is a row with its code as the row header, its name linking to `/lines/{id}`, and "Diversion, Delay" in the Disruptions column when an active diversion and a delay affect it, and the screen has no "See all disruptions" link

#### Scenario: Passenger opens the Stops tab

- **WHEN** a passenger opens `/stops`, a planned diversion affects Santos, and an active delay affects line 3, which serves Santos and Alcântara
- **THEN** Santos is a row with its name as the row header and link and "Diversion, Delay" in the Disruptions column, and Alcântara shows "Delay"

#### Scenario: Line data unavailable

- **WHEN** the lines cannot be read on the Stops tab
- **THEN** each stop shows only its own disruptions, Santos "Planned: Diversion"

#### Scenario: Long names

- **WHEN** a line or stop name is longer than two lines of its column
- **THEN** it ends in "…" after two lines, its link keeps the whole name, and its row is as tall as the others

#### Scenario: Passenger searches lines

- **WHEN** a passenger searches the lines for a code or for words of a name
- **THEN** only the matching rows are listed, found in the browser as the lines endpoint has no name filter

### Requirement: Disruptions filtered by a time window

The web application SHALL let a passenger narrow the Disruptions screen to the disruptions starting in a period, with From and To day fields and optional time fields in Lisbon time, a day alone meaning its 00:00 for From and its end for To, either end open, applied with the words on Search or Enter.
Implements: FR-INF-08, NFR-DAT-03, NFR-USA-01

#### Scenario: From day alone

- **WHEN** a passenger types only 11 December in From and presses Enter, with disruptions starting on 10 and 11 December
- **THEN** only those starting on 11 December or later are listed; those that began on the 10th are left out, though still in effect

#### Scenario: To day alone

- **WHEN** a passenger types only 10 December in To and selects Search
- **THEN** only the disruptions starting by the end of 10 December are listed

#### Scenario: Applied on Search

- **WHEN** a passenger changes a day without selecting Search or pressing Enter
- **THEN** the list does not change

#### Scenario: End before start

- **WHEN** the To field is earlier than the From field and the passenger searches
- **THEN** a status says the period ends before it starts, and the time fields filter nothing
