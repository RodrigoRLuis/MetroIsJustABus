# MetroIsJustABus — Features

Catalogue of the features the team will implement. Each feature is one GitHub sub-issue under the
issue of the component that owns it.

## How features are identified

- ID format: `FEAT-<COMPONENT>-NN`, where `NN` is the position of the sub-issue under its
  component issue.
- An ID is never renumbered or reused. A new feature takes the next free number of its component.
- The Requirements column repeats what each sub-issue states. `requirements.md` remains the source
  of truth for requirement IDs and priorities.

| Code | Component | Component issue |
|---|---|---|
| `CORE` | Core Backend | #21 |
| `TKT` | Ticketing Service | #24 |
| `NOT` | Notification Service | #22 |
| `WEB` | Passenger Web App | #20 |
| `BRK` | Message Broker | #25 |

## 1. Core Backend

| ID | Feature | Sub-issue | Requirements |
|---|---|---|---|
| FEAT-CORE-01 | Database Schema and API Contracts | #48 | NFR-ARC-04, NFR-COM-03, NFR-DEP-08 |
| FEAT-CORE-02 | Accounts and Authentication | #49 | FR-ACC-01 to FR-ACC-05, NFR-SEC-01, NFR-SEC-06 |
| FEAT-CORE-03 | Network Management | #50 | FR-NET-01, FR-NET-02, FR-NET-05, FR-NET-07 |
| FEAT-CORE-04 | Schedules and Trips | #51 | FR-NET-03, FR-NET-04, FR-OCC-01, NFR-DAT-03 |
| FEAT-CORE-05 | Passenger Information Consultation | #52 | FR-INF-01 to FR-INF-09, NFR-PRF-01 |
| FEAT-CORE-06 | Disruption Management | #53 | FR-DIS-01 to FR-DIS-07 |
| FEAT-CORE-07 | Domain Events and Outbox Publishing | #54 | FR-NET-06, FR-DIS-06, NFR-REL-02 |
| FEAT-CORE-08 | History and Audit Trail | #55 | FR-HIS-01, FR-HIS-02, FR-HIS-03 |

## 2. Ticketing Service

| ID | Feature | Sub-issue | Requirements |
|---|---|---|---|
| FEAT-TKT-01 | Database Schema and API Contracts | #33 | Not stated in the sub-issue |
| FEAT-TKT-02 | Ticket Types Management | #34 | FR-TKT (ticket types and management) |
| FEAT-TKT-03 | Ticket Purchase and Payment | #35 | FR-TKT (ticket acquisition and payment) |
| FEAT-TKT-04 | Ticket Lifecycle and Retrieval | #36 | FR-TKT (ticket lifecycle and retrieval) |
| FEAT-TKT-05 | Ticket Validation and History | #37 | FR-VAL-01 to FR-VAL-09 |
| FEAT-TKT-06 | Trip Occupancy and Capacity Tracking | #38 | FR-OCC-01 to FR-OCC-07 |
| FEAT-TKT-07 | Integration and Reliability Testing | #39 | NFR-COM, NFR-REL and NFR-TST (relevant requirements) |

Notes:

- FEAT-TKT-01 to FEAT-TKT-04 and FEAT-TKT-07 do not yet name individual requirement IDs. They
  should be refined to specific IDs from `requirements.md`.
- FEAT-TKT-03 uses locally simulated payment. See [ADR-009](docs/adr/009-simulated-ticket-payment.md).

## 3. Notification Service

| ID | Feature | Sub-issue | Requirements |
|---|---|---|---|
| FEAT-NOT-01 | Notification Database and Migrations | #40 | NFR-DEP-08, NFR-DAT-01, NFR-ARC-04 |
| FEAT-NOT-02 | Subscriptions and Notification Preferences | #41 | FR-SUB-01, FR-SUB-02, FR-SUB-03, NFR-SEC-01 |
| FEAT-NOT-03 | Consume Core Events from RabbitMQ | #42 | FR-NOT-05, NFR-COM-06, NFR-REL-06, NFR-AVL-01 |
| FEAT-NOT-04 | Resolve Affected Subscribers | #43 | FR-NOT-01, FR-NOT-02 |
| FEAT-NOT-05 | Deliver Notifications with Deduplication, Retries and Backoff | #44 | FR-NOT-03, FR-NOT-04, NFR-REL-01, NFR-PRF-03 |
| FEAT-NOT-06 | Notification History and Status API | #45 | FR-NOT-06, FR-HIS-01 |
| FEAT-NOT-07 | Notification Time Windows | #46 | FR-SUB-04, NFR-DAT-03 |

## 4. Passenger Web App

| ID | Feature | Sub-issue | Requirements |
|---|---|---|---|
| FEAT-WEB-01 | Application Shell and API Integration | #56 | NFR-USA-01, NFR-USA-04, NFR-AVL-03 |
| FEAT-WEB-02 | Account and Authentication Screens | #57 | FR-ACC-01, FR-ACC-02, FR-ACC-03, FR-ACC-05 |
| FEAT-WEB-03 | Network and Disruption Consultation Screens | #58 | FR-INF-01 to FR-INF-09, NFR-USA-02 |
| FEAT-WEB-04 | Ticket Screens | #59 | FR-TKT-02, FR-TKT-03, FR-TKT-04, FR-TKT-06, FR-OCC-05 |
| FEAT-WEB-05 | Subscription and Notification Screens | #60 | FR-SUB-01, FR-SUB-02, FR-SUB-03, FR-NOT-06, NFR-AVL-01 |
| FEAT-WEB-06 | Staff Administration Screens | #61 | FR-NET-01 to FR-NET-04, FR-DIS-01, FR-DIS-02, FR-TKT-01, FR-TKT-10, FR-VAL-09, FR-OCC-04, FR-HIS-02, FR-ACC-04 |
| FEAT-WEB-07 | Accessibility and End-to-End Tests | #62 | NFR-USA-03, NFR-TST-03 |

## 5. Message Broker

| ID | Feature | Sub-issue | Requirements |
|---|---|---|---|
| FEAT-BRK-01 | Durable Topology and Dead-Letter Routing | #63 | NFR-COM-02, NFR-REL-02, NFR-DEP-03 |
| FEAT-BRK-02 | Event Contracts and Versioning | #64 | NFR-COM-03, NFR-COM-08, NFR-TST-04 |
| FEAT-BRK-03 | Delivery Semantics and Retries | #65 | NFR-COM-05, NFR-COM-06, NFR-REL-06 |
| FEAT-BRK-04 | Health Checks and Observability | #66 | NFR-OBS-01, NFR-OBS-02, NFR-OBS-04, NFR-OBS-05, NFR-AVL-04 |
| FEAT-BRK-05 | Production Configuration and Security | #67 | NFR-SEC-02, NFR-SEC-05, NFR-DEP-02, NFR-DEP-05 |
| FEAT-BRK-06 | Failure and Recovery Testing | #68 | NFR-TST-02, NFR-TST-06, NFR-AVL-02 |
