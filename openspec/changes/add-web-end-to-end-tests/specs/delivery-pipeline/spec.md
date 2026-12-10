## ADDED Requirements

### Requirement: End-to-end journeys on the development deployment
After the development deployment passes its health probes, the pipeline SHALL run browser journeys against the deployed web app covering consultation, ticket purchase, a subscription and its notification, and staff disruption management. The journeys SHALL set up their own data through the published APIs, and a failing journey SHALL fail the run.
Implements: NFR-TST-03, NFR-TST-04, FR-INF-01, FR-INF-02, FR-TKT-03, FR-SUB-01, FR-NOT-02, FR-DIS-01, FR-DIS-02, FR-ACC-04

#### Scenario: Journeys pass on a healthy stack
- **WHEN** the development stack is healthy and the journeys run
- **THEN** a visitor finds a line, its stops in order and its disruption; a new passenger registers, signs in and buys a ticket that shows in their tickets; a passenger who follows a line sees the notification of a disruption registered on it afterwards; and a staff member previews, registers and resolves a disruption
- **AND** the pipeline continues to the remaining probes

#### Scenario: Staff screens refused to a visitor
- **WHEN** a visitor who is not signed in opens a staff address
- **THEN** the app shows the staff access notice and no staff form

#### Scenario: Notification is delivered late
- **WHEN** the notification of a disruption has not arrived when the passenger first opens their notifications
- **THEN** the journey refreshes the list until it arrives, for at most 60 seconds, without fixed sleeps
- **AND** the journey fails if it has not arrived by then

#### Scenario: A journey fails
- **WHEN** any journey fails
- **THEN** the pipeline run fails, the Playwright report with traces and screenshots is kept as a run artifact for 7 days, and the stack is torn down as usual

#### Scenario: Staff credentials for the run
- **WHEN** the journeys need a staff account
- **THEN** the pipeline creates one with the staff bootstrap command and a password generated for that run, masked in the logs, and never stored after the run

### Requirement: Read-only smoke after the production deploy
After a production deploy passes its probes, the pipeline SHALL run a read-only browser smoke check against the production web app. The check SHALL create no account and write no data, and its failure SHALL fail the run without rolling the deploy back.
Implements: NFR-TST-03

#### Scenario: Smoke passes
- **WHEN** a deploy to production has passed its probes
- **THEN** the smoke check reads core, ticketing and notification health through the web proxy, and opens the home, lines, tickets and disruptions screens, each showing its data or its empty message and no error notice

#### Scenario: A backend is down after the deploy
- **WHEN** a backend stops answering between the deploy probes and the smoke check
- **THEN** the smoke check fails, the run fails and names the failing check, and the deployed version stays in place
