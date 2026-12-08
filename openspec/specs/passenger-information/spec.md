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
- **THEN** the client calls `GET /api/v1/lines/{line_id}/timetable?date=<date>` and `GET /api/v1/trips?line_id=<line_id>&service_day_from=<date>&service_day_to=<date>` for today's Lisbon date and again for the picked date, and shows each template trip's local times per stop, ordered by the time at the first stop whatever order core returns them in

#### Scenario: Passenger views the trips of a date

- **WHEN** the trips of the date are listed
- **THEN** each trip is labelled and ordered by its scheduled departure from the first stop, a later expected time is shown beside it only when the trip runs, and when the schedule has trips but core has not generated them yet, the section says that live trip information is not available yet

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
