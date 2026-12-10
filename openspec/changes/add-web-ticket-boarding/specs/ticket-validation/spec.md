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
