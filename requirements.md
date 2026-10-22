# MetroIsJustABus — Requirements

## 1. Functional Requirements

### 1.1 Passenger information

| ID | Requirement | Priority |
|---|---|---|
| FR-INF-01 | The system shall allow passengers to list the lines of the network. | Must |
| FR-INF-02 | The system shall show, for a line, its ordered sequence of stops. | Must |
| FR-INF-03 | The system shall allow passengers to search/list stops and see which lines serve each stop. | Must |
| FR-INF-04 | The system shall show the schedule of a line for a selected date, according to the applicable day of week or operational condition. | Must |
| FR-INF-05 | The system shall show the scheduled trips of a line and the expected time at which each trip serves each stop. | Must |
| FR-INF-06 | The system shall show the next departures at a given stop, across all lines serving it. | Should |
| FR-INF-07 | Information shown to passengers shall reflect known changes to normal operation: active or planned disruptions, delays, cancellations and diversions. | Must |
| FR-INF-08 | Passengers shall be able to consult active and upcoming disruptions, filtered by line or stop. | Must |
| FR-INF-09 | Consultation of network, schedule and disruption information shall not require an account. | Should |

### 1.2 Network and schedule management

| ID | Requirement | Priority |
|---|---|---|
| FR-NET-01 | Staff shall be able to create, update and deactivate stops. | Must |
| FR-NET-02 | Staff shall be able to create, update and deactivate lines, including their ordered sequence of stops. | Must |
| FR-NET-03 | Staff shall be able to define schedules: the trips planned for each line and the expected time at each stop. | Must |
| FR-NET-04 | Staff shall be able to define when a schedule applies. | Must |
| FR-NET-05 | The system shall reject inconsistent network/schedule data. | Should |
| FR-NET-06 | Changes to network or schedule data that affect published information shall produce change events so that affected passengers can be notified. | Must |
| FR-NET-07 | Network and schedule changes shall be versioned or effective-dated, so that past trips, tickets and validations keep referring to the data valid at that time. | Should |

### 1.3 Disruptions

| ID | Requirement | Priority |
|---|---|---|
| FR-DIS-01 | Staff shall be able to register a disruption with its type, scope, time window and passenger-facing description. | Must |
| FR-DIS-02 | Staff shall be able to update, resolve or withdraw a disruption; resolved disruptions remain available as history. | Must |
| FR-DIS-03 | A delay registered for a trip shall update the expected times at the remaining stops of that trip. | Should |
| FR-DIS-04 | A cancellation shall mark the affected trips as cancelled in all passenger-facing information. | Must |
| FR-DIS-05 | A diversion shall indicate, for the affected trips, the stops not served and any alternative stops. | Should |
| FR-DIS-06 | Registering, updating or resolving a disruption shall produce an event used to notify affected passengers. | Must |
| FR-DIS-07 | Planned disruptions can be registered in advance and become effective automatically at their start time. | Should |

### 1.4 Ticket types and acquisition

| ID | Requirement | Priority |
|---|---|---|
| FR-TKT-01 | Staff shall be able to create and maintain ticket types defining price, validity period, conditions of use and number of permitted journeys. | Must |
| FR-TKT-02 | Passengers shall be able to consult the available ticket types and their conditions. | Must |
| FR-TKT-03 | A registered passenger shall be able to acquire a ticket of a selected type; the ticket is associated with their account. | Must |
| FR-TKT-04 | Ticket acquisition shall include a payment step. | Must |
| FR-TKT-05 | Ticket acquisition shall be idempotent: retried or repeated requests for the same purchase shall issue at most one ticket and charge at most once. | Must |
| FR-TKT-06 | Passengers shall be able to consult the tickets associated with their account, including state, remaining journeys and validity window. | Must |
| FR-TKT-07 | Each ticket shall follow an explicit lifecycle and the system shall only allow valid state transitions. | Must |
| FR-TKT-08 | Each ticket shall have a unique, non-guessable identifier that can be presented at validation. | Must |
| FR-TKT-09 | Changes to a ticket type shall not alter tickets already issued. | Should |
| FR-TKT-10 | Staff shall be able to consult and manage ticket-related information. | Should |

### 1.5 Ticket validation

| ID | Requirement | Priority |
|---|---|---|
| FR-VAL-01 | The system shall accept validation requests identifying the ticket, the trip, the stop and the time, and return an accept/reject decision. | Must |
| FR-VAL-02 | The decision shall consider the ticket type, the ticket's current state, its previous validations and the time of use. | Must |
| FR-VAL-03 | Rejections shall include a reason. | Should |
| FR-VAL-04 | Successful validations shall be recorded. | Must |
| FR-VAL-05 | A successful validation shall update the ticket state. | Must |
| FR-VAL-06 | A retried or duplicated validation request shall not record the validation twice nor consume more than one journey. | Must |
| FR-VAL-07 | Concurrent validations of the same ticket shall never violate ticket rules. | Must |
| FR-VAL-08 | Rejected validation attempts should be recorded for operational analysis. | Could |
| FR-VAL-09 | Staff shall be able to consult ticket usage and validation activity, filtered by ticket, ticket type, line, trip, stop and period, including aggregate figures. | Must |

### 1.6 Occupancy and capacity

| ID | Requirement | Priority |
|---|---|---|
| FR-OCC-01 | Each scheduled trip shall have a capacity. | Must |
| FR-OCC-02 | Successful validations shall update the occupancy of the corresponding trip. | Must |
| FR-OCC-03 | The system shall maintain the current occupancy and available capacity of trips in operation. | Must |
| FR-OCC-04 | Staff shall be able to consult occupancy and available capacity per trip, current and historical. | Must |
| FR-OCC-05 | Passengers shall see an occupancy indication for upcoming and ongoing trips where appropriate. | Should |
| FR-OCC-06 | Duplicated validation events shall not be counted twice in occupancy. | Must |
| FR-OCC-07 | The system shall apply a defined rule for decreasing occupancy as passengers leave the trip. | Should |

### 1.7 Accounts and access

| ID | Requirement | Priority |
|---|---|---|
| FR-ACC-01 | Passengers shall be able to create an account. | Must |
| FR-ACC-02 | Passengers and staff shall authenticate to access account-specific or staff functionality. | Must |
| FR-ACC-03 | Passengers shall be able to manage their profile and the contact data used for notifications. | Must |
| FR-ACC-04 | Staff functionality shall be restricted to users with a staff role. | Must |
| FR-ACC-05 | Passengers should be able to delete their account and personal data. | Could |

### 1.8 Subscriptions and notifications

| ID | Requirement | Priority |
|---|---|---|
| FR-SUB-01 | Passengers shall be able to subscribe to a line, a stop or a scheduled trip. | Must |
| FR-SUB-02 | Passengers shall be able to list, modify and remove their subscriptions. | Must |
| FR-SUB-03 | Passengers shall be able to set notification preferences: enabled channels and types of events of interest. | Must |
| FR-SUB-04 | Passengers should be able to restrict notifications to time windows. | Could |
| FR-NOT-01 | When a relevant change occurs, the system shall determine the affected passengers by matching the change against subscriptions, including indirect matches. | Must |
| FR-NOT-02 | Notifications shall be delivered through the channels chosen in the passenger's preferences. | Must |
| FR-NOT-03 | A passenger shall receive at most one notification per relevant change and channel, even when events or deliveries are retried or duplicated. | Must |
| FR-NOT-04 | The delivery status of each notification shall be recorded; failed deliveries shall be retried with backoff up to a limit. | Should |
| FR-NOT-05 | Changes that occur while the notification capability is unavailable shall not be lost and shall be notified after it recovers. | Must |
| FR-NOT-06 | Passengers should be able to consult their notification history in the web app. | Should |

### 1.9 History and audit

| ID | Requirement | Priority |
|---|---|---|
| FR-HIS-01 | The system shall retain historical records of trips, disruptions, tickets, validations, occupancy and notifications. | Must |
| FR-HIS-02 | Staff shall be able to consult past activity over a date range. | Should |
| FR-HIS-03 | The system should keep an audit trail of staff changes. | Should |

## 2. Non-Functional Requirements

### 2.1 Architecture and distribution

| ID | Requirement | Priority |
|---|---|---|
| NFR-ARC-01 | The system shall be a distributed, multi-component system; a single backend exposing all functionality through one REST API is not acceptable. | Must |
| NFR-ARC-02 | The system shall include at least: a passenger-facing web application; a core backend for the main domain; one or more independently deployable supporting backend services; and a notification capability across an independent application boundary. | Must |
| NFR-ARC-03 | Each component shall be independently buildable, versionable and deployable. | Must |
| NFR-ARC-04 | Components shall interact only through explicitly defined interfaces; each component owns its data and no database is shared across component boundaries. | Must |
| NFR-ARC-05 | Component responsibilities, boundaries and communication mechanisms shall be documented and justified. | Must |

### 2.2 Communication and integration

| ID | Requirement | Priority |
|---|---|---|
| NFR-COM-01 | Synchronous communication shall be used through appropriate APIs where an immediate answer is needed. | Must |
| NFR-COM-02 | Asynchronous/event-based communication shall be used for appropriate operations. | Must |
| NFR-COM-03 | Interfaces and exchanged data shall be explicitly specified in machine-readable form and versioned. | Must |
| NFR-COM-04 | The choice of communication mechanisms, protocols and data formats shall be justified. | Must |
| NFR-COM-05 | Every remote call shall use timeouts and bounded retries with backoff; temporarily unavailable components shall be handled. | Must |
| NFR-COM-06 | Duplicate messages and repeated operations shall be handled safely. | Must |
| NFR-COM-07 | Operations spanning multiple components shall maintain consistency through an explicit mechanism. | Must |
| NFR-COM-08 | Interfaces should evolve in a backward-compatible or versioned way so components can be deployed independently. | Should |

### 2.3 Availability and fault isolation

| ID | Requirement | Priority |
|---|---|---|
| NFR-AVL-01 | A failure of the notification capability shall not prevent consultation of lines, stops and schedules, ticket acquisition, validation or other unrelated functions. | Must |
| NFR-AVL-02 | A temporary failure of any single component shall degrade only the functions that depend on it. | Must |
| NFR-AVL-03 | The passenger web app should degrade gracefully instead of failing entirely. | Should |
| NFR-AVL-04 | Components should recover automatically after a restart without manual intervention. | Should |
| NFR-AVL-05 | The production system should achieve at least 99% availability during the evaluation period. | Could |

### 2.4 Reliability and data integrity

| ID | Requirement | Priority |
|---|---|---|
| NFR-REL-01 | Communication failures shall never cause the same ticket to be issued, the same validation to be recorded, or the same notification to be sent more than once. | Must |
| NFR-REL-02 | Events resulting from committed state changes shall not be lost. | Must |
| NFR-REL-03 | Concurrent updates to the same ticket or trip occupancy shall not cause lost updates. | Must |
| NFR-REL-04 | Committed data shall survive container restarts and redeployments. | Must |
| NFR-REL-05 | Production data should be backed up, with a documented and tested restore procedure. | Should |
| NFR-REL-06 | Event consumers should tolerate out-of-order delivery. | Should |

### 2.5 Performance and scalability

| ID | Requirement | Priority |
|---|---|---|
| NFR-PRF-01 | Consultation requests should respond within 500 ms under nominal load. | Should |
| NFR-PRF-02 | Validation decisions should be returned within 1 s. | Should |
| NFR-PRF-03 | Notifications should be delivered within 60 s of the triggering change under nominal conditions. | Should |
| NFR-PRF-04 | Occupancy should reflect successful validations within 10 s. | Should |
| NFR-PRF-05 | Performance targets shall be verified with automated performance/load tests. | Should |
| NFR-PRF-06 | Stateless components should support horizontal scaling. | Could |

### 2.6 Security and privacy

| ID | Requirement | Priority |
|---|---|---|
| NFR-SEC-01 | Passenger-specific and staff endpoints shall require authentication; authorization shall be role-based. | Must |
| NFR-SEC-02 | Secrets shall never be committed to the repository; they shall be injected at deployment through a secret-management mechanism. | Must |
| NFR-SEC-03 | External traffic in production should use HTTPS/TLS. | Should |
| NFR-SEC-04 | Ticket identifiers/tokens shall be tamper-proof so they cannot be forged or guessed. | Must |
| NFR-SEC-05 | Service-to-service communication should be authenticated or restricted to internal networks. | Should |
| NFR-SEC-06 | Passwords shall be stored with a strong adaptive hash; personal data shall be minimized and handled in line with the GDPR. | Must |
| NFR-SEC-07 | The pipeline should include dependency, container-image and static security scanning. | Should |
| NFR-SEC-08 | All external interfaces shall validate input and protect against common web vulnerabilities. | Must |

### 2.7 Observability and operations

| ID | Requirement | Priority |
|---|---|---|
| NFR-OBS-01 | Every component shall emit structured logs, collected centrally. | Must |
| NFR-OBS-02 | Metrics shall be collected and visualized in dashboards. | Must |
| NFR-OBS-03 | Correlation/trace IDs should be propagated across synchronous calls and events to diagnose cross-component failures. | Should |
| NFR-OBS-04 | Every component shall expose health endpoints used by orchestration and deployment validation. | Must |
| NFR-OBS-05 | Alerts should be raised for relevant failure conditions. | Should |
| NFR-OBS-06 | Every running component shall expose its version and source commit, so the deployed version can be verified. | Must |

### 2.8 Testing and verification

| ID | Requirement | Priority |
|---|---|---|
| NFR-TST-01 | Each component shall have automated unit tests. | Must |
| NFR-TST-02 | Automated integration tests shall cover each component with its real dependencies. | Must |
| NFR-TST-03 | Automated system/end-to-end tests shall exercise the deployed system. | Must |
| NFR-TST-04 | Interfaces and interactions between independently deployed components shall be verified. | Must |
| NFR-TST-05 | Automated code quality checks and static analysis shall run on every change. | Must |
| NFR-TST-06 | Automated tests shall cover failure and recovery scenarios: component unavailable, timeouts, duplicated requests/messages, restarts. | Must |
| NFR-TST-07 | Acceptance tests shall be traceable to functional requirements. | Must |
| NFR-TST-08 | Additional techniques shall be applied where appropriate: coverage analysis, mutation testing, performance and security testing. | Should |
| NFR-TST-09 | AI-generated artifacts shall be independently validated rather than assumed correct. | Must |

### 2.9 CI/CDE/CD

| ID | Requirement | Priority |
|---|---|---|
| NFR-CI-01 | Every change shall be built and tested automatically from the repository. | Must |
| NFR-CI-02 | Automated quality checks shall gate merges. | Must |
| NFR-CI-03 | The pipeline shall produce versioned deployable artifacts stored in a registry. | Must |
| NFR-CI-04 | The pipeline shall perform integration and system validation. | Must |
| NFR-CI-05 | The pipeline shall deploy automatically to the development environment and, through validation gates, to production. | Must |
| NFR-CI-06 | Validation gates shall exist before production deployment. | Must |
| NFR-CI-07 | Source-code versions, generated artifacts and deployed versions shall be traceable to each other. | Must |
| NFR-CI-08 | The pipeline shall run on a self-hosted CI/CD runner in the development environment. | Must |
| NFR-CI-09 | Unsuccessful builds or deployments shall fail fast, block promotion and give actionable feedback to developers and AI agents. | Must |
| NFR-CI-10 | The same artifact should be promoted from development to production. | Should |

### 2.10 Deployment and infrastructure

| ID | Requirement | Priority |
|---|---|---|
| NFR-DEP-01 | All application components and supporting services shall be containerized. | Must |
| NFR-DEP-02 | Separate development and production environments shall exist, isolated in hosts/networks, data and credentials. | Must |
| NFR-DEP-03 | Environment provisioning and configuration shall be reproducible and version-controlled. | Must |
| NFR-DEP-04 | A deployment strategy shall be selected, implemented and justified. | Must |
| NFR-DEP-05 | Configuration shall be externalized per environment; secrets, persistent data, networks and service dependencies shall be managed explicitly. | Must |
| NFR-DEP-06 | Deployments shall be validated automatically, with a mechanism to recover from unsuccessful deployments. | Must |
| NFR-DEP-07 | Production deployments should cause no or minimal downtime for passenger-facing functions. | Should |
| NFR-DEP-08 | Database schema migrations should be versioned, automated and compatible with the deployment strategy. | Should |
| NFR-DEP-09 | The final version shall be deployed and operational in production at final delivery. | Must |

### 2.11 Data management

| ID | Requirement | Priority |
|---|---|---|
| NFR-DAT-01 | Each type of information shall have a defined lifecycle and retention policy. | Must |
| NFR-DAT-02 | Validation records should be append-only. | Should |
| NFR-DAT-03 | Timestamps shall be stored in UTC and shown in local time, correctly handling daylight-saving changes and trips that run past midnight. | Must |

### 2.12 Usability

| ID | Requirement | Priority |
|---|---|---|
| NFR-USA-01 | The passenger web app shall be responsive and usable on mobile devices. | Must |
| NFR-USA-02 | Disruption information shall be clearly highlighted wherever affected lines, stops or trips are displayed. | Should |
| NFR-USA-03 | The passenger web app should follow basic WCAG 2.1 AA accessibility guidelines. | Could |
| NFR-USA-04 | The user interface should be available in English, optionally in Portuguese. | Could |

### 2.13 Maintainability and traceability

| ID | Requirement | Priority |
|---|---|---|
| NFR-MNT-01 | Requirements, design decisions, implementation tasks, verification activities and artifacts shall be traceable. | Must |
| NFR-MNT-02 | Requirements, data model, architecture, interfaces, implementation and tests shall be kept consistent as the system evolves. | Must |
| NFR-MNT-03 | Documentation shall be kept up to date: run/build instructions, architecture, API specifications, ADRs, operational runbooks. | Must |
| NFR-MNT-04 | Coding standards should be enforced automatically. | Should |
