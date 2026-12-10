## ADDED Requirements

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
