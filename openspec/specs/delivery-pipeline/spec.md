# delivery-pipeline Specification

## Purpose
Automates repository integration, code validation, container builds, and deployment verification for the development environment.

## Requirements

### Requirement: Automated Integration and Validation
The continuous integration pipeline SHALL execute on every pull request and push to PR branches, running code linting, automated unit/contract tests, and OpenSpec strict validation.
Implements: NFR-TST-01, NFR-TST-05, NFR-TST-09

#### Scenario: Pull request triggers verification
- **WHEN** a pull request is opened or updated with new commits
- **THEN** the pipeline runs `python -m ruff check`, `python -m pytest`, and `openspec validate --all --strict`
- **AND** a failure in any check causes the pipeline run to fail

### Requirement: Container Image Build
The pipeline SHALL build Docker container images for all application components (`web`, `core`, `ticketing`, `notification`) using the repository Dockerfiles without reliance on local host dependencies.
Implements: NFR-DEP-01, NFR-DEP-03

#### Scenario: Docker build produces container images
- **WHEN** the validation steps succeed
- **THEN** `docker compose build` builds all application images with pinned dependencies and outputs zero build errors

### Requirement: Development Environment Deployment and Validation
The pipeline SHALL deploy the containerized services into an isolated development execution environment and verify their availability through automated health check probes. The development deployment SHALL run with an access-token key pair generated for that deployment alone, never with key material from the repository or the committed example configuration.
Implements: NFR-DEP-02, NFR-DEP-04, NFR-DEP-06, NFR-SEC-02, NFR-DEP-05

#### Scenario: Development deployment starts and passes readiness probes
- **WHEN** application containers are started in the development environment
- **THEN** HTTP requests to `GET /health` and `GET /version` on each backend service return status 200 within a bounded timeout
- **AND** failure of any service to become healthy marks the deployment as unsuccessful

#### Scenario: Signing keys generated for each deployment
- **WHEN** the pipeline deploys to the development environment
- **THEN** it generates a fresh RSA key pair for that run, core receives its `JWT_PRIVATE_KEY`, and ticketing and notification receive its `JWT_PUBLIC_KEY`, without the key being printed or stored after the run
- **AND** after the health probes pass, a smoke check registers a passenger, logs in and reads `GET /api/v1/accounts/me` with the issued token, and the deployment is unsuccessful if any of these fails

#### Scenario: Signing key missing or invalid
- **WHEN** core is started in the development environment without a valid `JWT_PRIVATE_KEY`
- **THEN** core does not become healthy and the deployment is marked unsuccessful
- **AND** the pipeline output names the missing or invalid `JWT_PRIVATE_KEY` without printing any secret value

### Requirement: Deployment waits for the broker and event workers

A deployment SHALL succeed only when, within its probe time and besides the HTTP probes, the broker is healthy, the topology load exited with status 0, and `core-worker` and `notification-worker` are healthy. A failed production deployment SHALL be rolled back to the last healthy commit. Observability services SHALL be reported but SHALL NOT fail a production deployment.

Implements: NFR-OBS-04, NFR-DEP-06, NFR-AVL-04, NFR-AVL-02

#### Scenario: Healthy broker and workers

- **WHEN** a commit is deployed and the broker, the topology load and both event workers become healthy within the probe time
- **THEN** the deployment succeeds, and in production the commit is recorded as the last healthy one

#### Scenario: Broker never becomes healthy

- **WHEN** a commit is deployed and the broker's healthcheck does not pass within the probe time, while every HTTP probe passes
- **THEN** the deployment is marked unsuccessful
- **AND** in production the stack is rolled back to the last healthy commit, and the run fails and names the unhealthy service

#### Scenario: Topology load fails

- **WHEN** the broker topology load exits with a non-zero status
- **THEN** the deployment is marked unsuccessful and the topology load's output is shown, without any credential

#### Scenario: Event worker unhealthy

- **WHEN** `core-worker` or `notification-worker` is still unhealthy at the end of the probe time
- **THEN** the deployment is marked unsuccessful and names that worker

#### Scenario: Observability service unhealthy in production

- **WHEN** a production deployment passes every application and broker probe but an observability service is unhealthy
- **THEN** the deployment succeeds
- **AND** the run shows a warning naming the unhealthy observability service

#### Scenario: Broker restarts after a deployment

- **WHEN** the broker restarts after a successful deployment
- **THEN** the broker, `core-worker` and `notification-worker` become healthy again without manual action, and the events waiting in the outbox and queues are delivered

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

### Requirement: Failure and recovery tests run on every development deployment

The development deployment SHALL run the broker failure and recovery tests on the stack it deployed, on every run, after its readiness probes, smoke checks and broker access checks and before teardown. A failing test SHALL fail the run. The tests SHALL be skipped, not failed, wherever no disposable stack is configured for them.

Implements: NFR-TST-06, NFR-TST-02, NFR-AVL-02

#### Scenario: Recovery verified on each run

- **WHEN** the development deployment's stack is healthy and its checks have passed
- **THEN** the pipeline runs the failure and recovery tests against that stack
- **AND** the run succeeds only if they all pass.

#### Scenario: A recovery test fails

- **WHEN** an event is not delivered within its deadline after recovery, or a function fails while the broker is down
- **THEN** the run fails, naming the test
- **AND** the logs of `rabbitmq`, `core-worker`, `ticketing` and `notification-worker` are shown, without any secret value.

#### Scenario: No stack configured

- **WHEN** the test suite runs without the Compose command of a disposable stack, as in `make test` or the backend job
- **THEN** the failure and recovery tests are reported as skipped and stop no container.
