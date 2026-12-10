## ADDED Requirements

### Requirement: Service request metrics

Core, ticketing and notification SHALL each expose on `GET /metrics`, in the Prometheus text format, the count and the duration distribution of the HTTP requests they answered, labelled by route template, method and status code. Recording a request SHALL NOT change its response.

Implements: NFR-OBS-02

#### Scenario: A request is counted

- **WHEN** ticketing answers `GET /api/v1/tickets/{ticket_id}` with status 200
- **THEN** its next `GET /metrics` response shows the request count for route `/api/v1/tickets/<ticket_id>`, method `GET` and status `200` one higher than before
- **AND** a duration observation for the same labels

#### Scenario: Server error counted

- **WHEN** core answers a request with status 503 because its database is unreachable
- **THEN** the request is counted with status `503` and its route template

#### Scenario: Unknown path

- **WHEN** a client requests `/api/v1/no-such-thing/123` and the service answers 404
- **THEN** the request is counted under the fixed unmatched route value, so the raw path never becomes a label

#### Scenario: Unknown method

- **WHEN** a client sends a request with a method token such as `FOO`, outside GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS
- **THEN** the request is counted under one fixed method value, so the client's token never becomes a label

#### Scenario: Operational endpoints not counted

- **WHEN** the healthcheck calls `/health` every 5 s and Prometheus calls `/metrics` every 15 s
- **THEN** neither call changes any request count, because `/health`, `/version` and `/metrics` are not counted

#### Scenario: Service restarts

- **WHEN** a backend restarts
- **THEN** its counts start again from zero and the collected rates show no negative spike

### Requirement: Metrics endpoint kept internal

The metrics endpoint of each backend SHALL be reachable on the internal deployment network only. The public web entry point SHALL answer `404` for the metrics path of every backend and SHALL NOT forward the request to it.

Implements: NFR-SEC-05, NFR-OBS-02

#### Scenario: Metrics requested through the web proxy

- **WHEN** someone requests `/api/core/metrics`, `/api/ticketing/metrics` or `/api/notification/metrics` on the web entry point
- **THEN** the response is `404` and no backend receives the request

#### Scenario: Other routes still proxied

- **WHEN** someone requests `/api/core/health` on the web entry point
- **THEN** the request still reaches core as before

### Requirement: Service metrics collection

The deployment SHALL collect the request metrics of core, ticketing and notification every 15 seconds and retain them for 7 days, in development and on the production host alike. A backend that cannot be reached SHALL be recorded as down.

Implements: NFR-OBS-02, NFR-DAT-01

#### Scenario: Backend down

- **WHEN** notification is stopped
- **THEN** the metrics collector records the notification target as down and keeps retrying on every interval
- **AND** collection resumes without manual action when notification is back

#### Scenario: Metrics collector down

- **WHEN** the metrics collector is stopped
- **THEN** core, ticketing and notification keep answering requests as before

### Requirement: Services dashboard

A dashboard provisioned from the repository SHALL show, for each of core, ticketing and notification, its requests per second, its 4xx rate, its 5xx rate, its 95th-percentile request duration, and whether its metrics target is up. It SHALL be reachable only after logging in, like the broker dashboard.

Implements: NFR-OBS-02

#### Scenario: Rates, errors and latency visible per service

- **WHEN** an operator opens the Services dashboard after logging in
- **THEN** each panel shows one series per service: core, ticketing and notification

#### Scenario: Dashboard provisioned from the repository

- **WHEN** the stack is deployed on a host with no observability data
- **THEN** the Services dashboard exists without any manual setup

#### Scenario: A service is down

- **WHEN** ticketing is stopped
- **THEN** the dashboard shows ticketing as down, and the panels of core and notification keep their data

### Requirement: Service error alert

The deployment SHALL raise `ServiceErrorRate` for a backend when more than 5% of its counted requests returned a 5xx status, measured over a 2-minute window, and the condition has held for 5 minutes. It SHALL be delivered like the broker alerts, with a resolution notice when it clears.

Implements: NFR-OBS-05

#### Scenario: Sustained server errors

- **WHEN** 10% of core's requests return 503 for 5 minutes
- **THEN** a `ServiceErrorRate` alert naming core is sent

#### Scenario: Short burst of errors

- **WHEN** ticketing returns 5xx for 2 minutes and then recovers
- **THEN** no `ServiceErrorRate` alert is sent

#### Scenario: Client errors only

- **WHEN** 50% of notification's requests return 401 or 404 for 10 minutes
- **THEN** no `ServiceErrorRate` alert is sent

#### Scenario: No traffic

- **WHEN** a backend receives no counted request for 10 minutes
- **THEN** no `ServiceErrorRate` alert is sent
