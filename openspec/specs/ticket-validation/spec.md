# ticket-validation Specification

## Purpose

Authorize ticket use when a passenger boards and retain validation decisions for operational history.

## Requirements

### Requirement: Passenger boarding decisions

Ticketing SHALL authenticate the passenger and validate their ticket using its purchased revision, remaining journeys, the server's UTC time and the Core trip snapshot, including the boarding window. Completed decisions SHALL return 200 with a stable validation ID and a reason code for each rejection.
Implements: FR-VAL-01, FR-VAL-02, FR-VAL-03, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03

#### Scenario: Validate a held ticket
- **WHEN** a signed-in passenger presents their usable ticket at a served stop at or after the first served stop's expected time and before the last served stop's expected time on a scheduled trip
- **THEN** Ticketing returns 200 with an accepted decision and the UTC decision instant.

#### Scenario: Reject an unusable ticket
- **WHEN** a held ticket is expired, exhausted or before the start of its validity window
- **THEN** Ticketing returns 200 with a rejected decision and a specific reason code without consuming a journey.

#### Scenario: Validate during a diversion
- **WHEN** an active trip snapshot replaces a skipped stop with an alternative
- **THEN** the alternative is eligible at its position in the trip if a served stop follows it, while the skipped stop is ineligible unless separately served at a position with a later served stop.
- **WHEN** the requested stop is not eligible for boarding
- **THEN** Ticketing returns 422 STOP_OUTSIDE_TRIP and records no completed decision.

#### Scenario: Last served stop is arrival only
- **WHEN** the requested stop is served only at the terminal position of the trip, including a diversion alternative at that position
- **THEN** Ticketing returns 422 STOP_OUTSIDE_TRIP even during the boarding window and records no completed decision or journey consumption.

#### Scenario: Trip cannot board
- **WHEN** the requested trip is cancelled or withdrawn
- **THEN** Ticketing returns a rejected decision with a trip-status reason and consumes no journey.

#### Scenario: Outside the trip's boarding window
- **WHEN** a passenger presents a usable ticket before the first served stop's expected instant or at or after the last served stop's expected instant
- **THEN** Ticketing records a rejection with TRIP_OUTSIDE_BOARDING_WINDOW and consumes no journey.

#### Scenario: Trip crosses midnight
- **WHEN** a trip starts before Lisbon midnight and the decision occurs after midnight but before the last served stop's expected instant
- **THEN** the new calendar day does not invalidate the boarding.
- **WHEN** the expected stop times span a Lisbon clock change
- **THEN** the UTC instants still define the same inclusive start and exclusive end.

#### Scenario: Credentials and resource ownership
- **WHEN** the token is missing or invalid, or the verified role is staff
- **THEN** Ticketing returns 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.
- **WHEN** a passenger presents an unknown ticket or a ticket owned by another account
- **THEN** both return 404 NOT_FOUND without disclosing ticket or trip details.

#### Scenario: Trip missing from the local read model
- **WHEN** Core confirms the trip does not exist
- **THEN** Ticketing returns 404 NOT_FOUND.
- **WHEN** Core cannot return the missing trip within the backfill budget
- **THEN** Ticketing returns 503 DEPENDENCY_UNAVAILABLE without consuming a journey or committing a decision.
- **WHEN** the local snapshot exists and Core is unavailable
- **THEN** Ticketing can decide using that snapshot.

#### Scenario: UTC validity boundaries
- **WHEN** the decision instant reaches the exclusive validity end or precedes the inclusive start, including windows crossing midnight or a daylight-saving transition in Lisbon
- **THEN** the same UTC comparisons apply regardless of the supplied time offset.
- **WHEN** the client submits a timestamp from before expiry after the ticket has expired
- **THEN** the submitted time does not extend the validity window.

### Requirement: Validation ledger and safe journey consumption

Ticketing SHALL append each completed decision and atomically consume one journey only on acceptance. Ticketing SHALL replay the original completed decision for an identical request under the same account and key, and SHALL reject reuse of that key for different input.
Implements: FR-VAL-04, FR-VAL-05, FR-VAL-06, FR-VAL-07, FR-VAL-08, NFR-REL-01, NFR-REL-03, NFR-DAT-01

#### Scenario: Replay and conflicting reuse
- **WHEN** an identical request is retried using the same account and key, including after a lost response or restart
- **THEN** the original decision and ID are returned and no additional journey or validation is recorded.
- **WHEN** the same account reuses the key with different input
- **THEN** Ticketing returns 409 IDEMPOTENCY_CONFLICT and preserves the original decision.

#### Scenario: Competing boardings
- **WHEN** two requests with different keys concurrently attempt to use the same ticket's final journey
- **THEN** exactly one can be accepted, the ticket becomes exhausted and the rejected decision consumes nothing.

#### Scenario: Commit fails
- **WHEN** storage fails before both the journey update and the decision commit
- **THEN** neither change is durable, the API reports 503 DEPENDENCY_UNAVAILABLE and a retry can complete once.

#### Scenario: Occupancy consumes the ledger
- **WHEN** Ticketing's occupancy worker processes a committed accepted validation
- **THEN** it can record one contribution under the validation ID, including across retries, and rejected decisions contribute nothing.

### Requirement: Staff validation history and totals

Ticketing SHALL restrict validation history to verified staff and SHALL return paginated decisions, a continuation cursor when applicable, and totals for all records matching the supplied ticket, ticket type, line, trip, stop and UTC period filters.
Implements: FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03, NFR-ARC-04

#### Scenario: Combined filters and aggregate counts
- **WHEN** staff combine any supported filters
- **THEN** the filters are combined with AND, `from` is inclusive and `until` exclusive, and accepted and rejected totals cover exactly that selection.
- **WHEN** the selection is empty
- **THEN** Ticketing returns an empty validation list and two zero totals.

#### Scenario: Continue through a selection
- **WHEN** the selection exceeds the requested page size, which defaults to 50 and can range from 1 to 100
- **THEN** Ticketing returns at most that many validations ordered by decision time and validation ID descending, along with a next cursor.
- **WHEN** staff continue with that cursor and the same filters and limit
- **THEN** the next page starts after the last returned validation. Each page reports the totals of the whole matching selection at that request and the final page returns a null cursor.
- **WHEN** a cursor is malformed or used with different filters or limit
- **THEN** Ticketing returns 400 INVALID_INPUT.

#### Scenario: Invalid bounds
- **WHEN** a filter is malformed or `from` is at or after `until`
- **THEN** Ticketing returns 400 INVALID_INPUT.

#### Scenario: Local-time boundaries
- **WHEN** the period spans midnight or a daylight-saving transition with explicit offsets
- **THEN** the service compares UTC instants and applies the same inclusive and exclusive bounds.

#### Scenario: Authorization and storage failure
- **WHEN** the caller lacks valid credentials or presents a verified passenger token
- **THEN** the API returns 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN, respectively.
- **WHEN** Ticketing storage is unavailable
- **THEN** the API returns 503 DEPENDENCY_UNAVAILABLE without partial history or totals.

### Requirement: Staff consult validation activity in the web application

The web application SHALL let staff filter validation activity by ticket, ticket type, line, trip, stop and a period of Lisbon dates, SHALL show the accepted and rejected totals of the whole selection, and SHALL list the validations with their decision, reason, stop and time in Lisbon, paged with the history's cursor.
Implements: FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-DAT-03, NFR-COM-05

#### Scenario: Staff filter validations by line and period

- **WHEN** staff filter by a line and the period `2026-12-07` to `2026-12-07`
- **THEN** Ticketing receives the line, `from` and `until` as the Lisbon day's bounds in UTC, and the screen shows the totals and each validation, with a rejection's reason

#### Scenario: Staff load the next page

- **WHEN** Ticketing answers with a `next_cursor` and staff choose "Load more"
- **THEN** Ticketing receives the cursor with the same filters and limit, and the totals stay those of the whole selection

#### Scenario: Ticketing is down

- **WHEN** the validation read answers `503` twice
- **THEN** the screen shows that the data could not be loaded, with the correlation id and a retry

#### Scenario: The session expired

- **WHEN** Ticketing answers the validation read with `401`
- **THEN** the session ends and the screen asks the user to sign in again

### Requirement: Passengers board with a ticket in the web application

The web application SHALL let a passenger board with a usable ticket on a running trip at a stop it picks up from, SHALL resend the same key and body until Ticketing answers, and SHALL show the decision in words.
Implements: FR-VAL-01, FR-VAL-03, FR-VAL-05, FR-VAL-06, FR-TKT-06, FR-TKT-08, FR-OCC-02, NFR-COM-05, NFR-COM-06, NFR-SEC-01, NFR-DAT-03, NFR-USA-04

#### Scenario: Passenger boards a running trip

- **GIVEN** at 10:00 in Lisbon a trip of line 7 from 09:50 to 10:15 and a day pass with 7 journeys
- **WHEN** the passenger chooses Board on the day pass, line 7, that trip and the preselected next stop, and validates
- **THEN** Ticketing receives the ticket, trip and stop ids and `validated_at` `2026-12-07T10:00:00Z`, with a new Idempotency-Key and the passenger's token
- **AND** the screen says the boarding was accepted and the ticket shows 6 journeys

#### Scenario: Only running trips and boarding stops are offered

- **WHEN** the passenger chooses a line
- **THEN** only its scheduled trips between their first and last served stop's expected times are offered, ordered by departure, read from yesterday's and today's service days
- **AND** the stops offered are the served stops and diversion alternatives with another served stop after them, never the terminal

#### Scenario: Trip running past midnight

- **GIVEN** a trip of the 2026-12-06 service day from 23:50 to 00:20 Lisbon
- **WHEN** the passenger chooses its line at 00:05 on 2026-12-07
- **THEN** the trips of the 2026-12-06 and 2026-12-07 service days are read, the trip is offered, and the next stop is the one expected at 00:10

#### Scenario: Clock change

- **GIVEN** Lisbon moves to UTC+1 at 01:00 UTC on 2027-03-28 and back to UTC+0 at 01:00 UTC on 2026-10-25
- **WHEN** the passenger chooses a line at 00:30 Lisbon on either day, at 00:30 Lisbon the day after the spring change, or at 23:30 Lisbon at the end of the 25-hour autumn day
- **THEN** the read service days are always the Lisbon day before and the Lisbon day itself
- **AND** a trip expected at 00:50 UTC, 01:10 UTC and 01:20 UTC on 2027-03-28 (00:50 WET, 02:10 and 02:20 WEST) is offered at 01:05 UTC, with the second stop next, and not at 01:20 UTC, because its window is read from instants

#### Scenario: Boarding refused

- **WHEN** Ticketing answers `rejected` with `TICKET_NOT_YET_VALID`, `TICKET_EXPIRED`, `TICKET_EXHAUSTED`, `TRIP_CANCELLED`, `TRIP_WITHDRAWN` or `TRIP_OUTSIDE_BOARDING_WINDOW`
- **THEN** the screen shows that reason as a translated sentence, the ticket keeps its journeys, and an unknown code is shown as the code

#### Scenario: Stop not served or item gone

- **WHEN** Ticketing answers `422 STOP_OUTSIDE_TRIP` or `404`
- **THEN** the screen says so, says no journey was used, and lets the passenger choose again with a new attempt

#### Scenario: No answer

- **WHEN** the boarding times out, fails on the network, or answers `503` with any code
- **THEN** the screen says it may have been recorded, blocks other boardings, and Try again sends the same body and Idempotency-Key, so at most one journey is used
- **AND** after a reload of the page the same attempt is offered again

#### Scenario: Pressed twice

- **WHEN** the passenger presses Validate twice before the answer
- **THEN** Ticketing receives one request

#### Scenario: No trip running

- **WHEN** no trip of the chosen line is running now
- **THEN** the screen says so and Validate stays disabled

#### Scenario: Session ended

- **WHEN** Ticketing answers `401`
- **THEN** the session ends and the attempt is kept for the same account, to retry with the same key after signing in

#### Scenario: Not a passenger

- **WHEN** a visitor or a staff member opens Tickets, or a ticket is exhausted
- **THEN** no Board action is shown
