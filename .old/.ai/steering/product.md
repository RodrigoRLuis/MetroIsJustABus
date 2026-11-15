# MetroIsJustABus — Product Vision

## Value Proposition

MetroIsJustABus is an urban public transportation information and ticketing system that enables passengers to access bus network information, manage tickets, and receive relevant service notifications through a unified web application.

The system also supports transport operators in managing network information, monitoring operations, and communicating service disruptions to passengers.

## The Problem We Solve

1. **Fragmented transport information:** Passengers need reliable access to bus lines, stops, schedules, and planned trips.
2. **Limited disruption visibility:** Delays, cancellations, and route diversions can affect passenger journeys without passengers being adequately informed.
3. **Complex ticket management:** Passengers need a convenient way to acquire, consult, and validate transport tickets.
4. **Insufficient occupancy information:** Passengers and operational staff may lack information about vehicle occupancy and available capacity.
5. **Inefficient communication:** Transport operators need mechanisms to notify affected passengers when relevant operational changes occur.
6. **Operational complexity:** Managing network information, schedules, tickets, and disruptions requires coordinated processes.

## Solution

MetroIsJustABus provides an integrated platform with the following capabilities:

- **Transport network information:** Access to bus lines, stops, schedules, and scheduled trips.
- **Disruption management:** Management and communication of delays, cancellations, diversions, and other operational disruptions.
- **Digital ticketing:** Acquisition, consultation, and validation of different ticket types according to their validity conditions.
- **Occupancy monitoring:** Monitoring of trip occupancy and available capacity, including changes resulting from passenger activity.
- **Passenger accounts:** Account management and personalized subscriptions to relevant transport information.
- **Notifications:** Notifications about changes affecting subscribed lines, stops, or trips.
- **Operational management:** Tools for authorized staff to maintain transport network information, schedules, tickets, and disruptions.
- **Reliable distributed operations:** Ensure that temporary component failures do not unnecessarily disrupt unrelated functionality, while preventing duplicate ticket issuance, validations, and notifications.
- **Component interoperability:** Support synchronous API communication and asynchronous event-based interactions between independently deployable components, with appropriate handling of communication failures and retries.

The solution follows a distributed, multi-component architecture with independently deployable services communicating through explicitly defined interfaces.

## What This Product Is NOT

The following capabilities are outside the currently described product scope:

- Not a complete fleet management platform for vehicle maintenance, fuel consumption, or driver scheduling.
- Not a route optimization or automatic transport network planning system.
- Not a ride-hailing or on-demand transportation platform.
- Not a general-purpose navigation application covering all transportation modes.
- Not a financial or accounting management platform for transport operators.

These exclusions clarify the product boundaries and do not introduce additional requirements.

## Audience

1. **Passengers:** Individuals who use urban buses and need access to network information, schedules, tickets, occupancy information, and service notifications.
2. **Operational staff:** Authorized personnel responsible for maintaining network and schedule information, managing tickets, and registering operational disruptions.
3. **Transport operators:** Organizations responsible for operating the urban bus network and overseeing its services.

## Core Features (MVP)

1. **Passenger accounts:** Account creation and management.
2. **Network consultation:** Access to bus lines, stops, schedules, and scheduled trips.
3. **Disruption information:** Consultation of delays, cancellations, diversions, and their effects on transport services.
4. **Ticket management:** Acquisition and consultation of tickets with different validity conditions.
5. **Ticket validation:** Verification of ticket validity based on ticket type, current state, previous validations, and time of use, with successful validations recorded.
6. **Occupancy monitoring:** Tracking of occupancy and available capacity for scheduled trips.
7. **Subscriptions and notifications:** Subscription to relevant transport information and notification of operational changes.
8. **Operational administration:** Management of network information, schedules, tickets, and disruptions by authorized staff.

## Future Features (v2+)

The following are potential future enhancements and are not part of the currently established requirements:

- Integration with external mapping and navigation services.
- Historical analytics and advanced reporting dashboards.
- Native mobile applications.
- Journey planning with multimodal transport integration.
- Predictive arrival times based on historical and real-time operational data.

These features require further stakeholder analysis and explicit approval before being included in the project scope.

## Success Metrics

The following metrics are proposed indicators of product success. Specific numerical targets have not yet been established.

- **Functional coverage:** Percentage of agreed functional requirements implemented and validated.
- **Service availability:** Availability of passenger-facing services during normal operation and partial component failures.
- **Ticket validation reliability:** Percentage of valid ticket validation requests processed correctly without duplicate records.
- **Notification reliability:** Percentage of relevant operational changes resulting in successful notifications to affected subscribers.
- **Information consistency:** Consistency between network schedules, disruptions, and passenger-facing information.
- **System performance:** Response times for common passenger operations, including schedule consultation and ticket validation.
- **User acceptance:** Successful completion of representative passenger and operational staff scenarios during acceptance testing.

Metric targets and measurement methods should be defined during requirements refinement and validation planning.