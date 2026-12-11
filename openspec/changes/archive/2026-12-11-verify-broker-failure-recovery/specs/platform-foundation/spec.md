## ADDED Requirements

### Requirement: Deployed event path recovers from broker and consumer failures

On the deployed Compose stack, an event that core has committed SHALL reach each consumer that is subscribed to it after a broker restart, after that consumer was stopped, and after the broker was down when the change was made, without manual intervention and with its effect applied once. Recovery SHALL be verified by automated tests that stop, start and restart the real containers.

Implements: NFR-TST-06, NFR-TST-02, NFR-REL-02, NFR-AVL-04

#### Scenario: Event waits in its queue through a broker restart

- **GIVEN** a passenger subscribed to a line, and `notification-worker` stopped
- **WHEN** staff registers a disruption on that line, its event is in notification's queue, the broker is restarted with its volume kept, and `notification-worker` is started again
- **THEN** within 60 s of the worker becoming healthy the passenger has exactly one notification for that disruption.

#### Scenario: Notification consumer down while events are published

- **GIVEN** a passenger subscribed to a line, and `notification-worker` stopped
- **WHEN** staff registers a disruption on that line and `notification-worker` is started again
- **THEN** within 60 s of the worker becoming healthy the passenger has exactly one notification for that disruption.

#### Scenario: Ticketing down while a trip changes

- **GIVEN** a trip that ticketing already holds with capacity 50, and the `ticketing` container stopped
- **WHEN** staff overrides that trip's capacity to 70 and `ticketing` is started again
- **THEN** within 60 s of ticketing becoming healthy its occupancy for that trip reports capacity 70.

#### Scenario: Broker down when the change is made

- **GIVEN** a passenger subscribed to a line, and `rabbitmq` stopped
- **WHEN** staff registers a disruption on that line
- **THEN** core accepts it with `201`
- **AND** when `rabbitmq` is started again, within 60 s of the broker and `notification-worker` becoming healthy the passenger has exactly one notification for that disruption, without any container being restarted by hand.

### Requirement: Functions without events stay available while the broker is down

While the broker is down, every function that does not depend on event delivery SHALL keep working: consulting lines, stops, timetables and trips in core, signing in, buying a ticket and validating it on a trip that ticketing already holds. Only the delivery of events SHALL wait for the broker. This SHALL be verified by automated tests against the deployed stack with `rabbitmq` stopped.

Implements: NFR-AVL-02, NFR-TST-06, NFR-TST-02

#### Scenario: Consultation while the broker is down

- **GIVEN** `rabbitmq` is stopped
- **WHEN** a client reads the lines, a line's timetable, a stop's departures and a trip from core
- **THEN** every request answers `200` with the seeded data.

#### Scenario: Purchase and validation while the broker is down

- **GIVEN** `rabbitmq` is stopped, and a trip that ticketing already holds
- **WHEN** a signed-in passenger buys a ticket and validates it on that trip, each with an `Idempotency-Key`
- **THEN** the purchase answers `201` with an issued ticket and the validation is accepted
- **AND** the trip's occupancy in ticketing counts the boarding.

#### Scenario: Access rules still apply while the broker is down

- **GIVEN** `rabbitmq` is stopped
- **WHEN** a client without a token tries to buy a ticket
- **THEN** ticketing answers `401` and creates no ticket.
