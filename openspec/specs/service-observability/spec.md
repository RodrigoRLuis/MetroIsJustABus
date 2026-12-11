# service-observability Specification

## Purpose
Makes the running system visible to the team. Logs from every component are collected in one place. Broker metrics and the request metrics of core, ticketing and notification are collected and shown in dashboards. Alerts are raised for broker failure conditions and for a sustained server-error rate in a backend. All of it is self-hosted with the deployment.

## Requirements

### Requirement: Central log collection

The deployment SHALL collect the log output of every container it runs into one central log store, labelled by Compose service, searchable from the dashboard service, and retained for 7 days. The broker SHALL write its logs as structured JSON lines. A failure of log collection SHALL NOT stop or slow any component.

Implements: NFR-OBS-01, NFR-DAT-01, NFR-AVL-02

#### Scenario: Component logs searchable in one place

- **WHEN** core, ticketing, notification, their workers, web or the broker writes a log line
- **THEN** the line can be found in the central log store, filtered by its service name, within 1 minute
- **AND** a JSON log line keeps its fields, including `correlation_id` when the component wrote one

#### Scenario: Broker logs are structured

- **WHEN** the broker starts, stops, accepts or closes a connection, or raises a resource alarm
- **THEN** it writes the event as a JSON line with a timestamp, a level and a message

#### Scenario: Log collector down

- **WHEN** the log collector or the central log store is stopped
- **THEN** every application component keeps serving and logging as before
- **AND** after the collector restarts, it ships the lines that are still in the container logs, without manual action

#### Scenario: Logs older than the retention period

- **WHEN** a collected log line is older than 7 days
- **THEN** the central log store deletes it

### Requirement: Broker metrics collection

The deployment SHALL collect broker metrics every 15 seconds and retain them for 7 days: for each consumer's primary, retry and dead-letter queue, the ready and unacknowledged messages and the consumer count; and for the broker, its publish, delivery, acknowledgement and dead-lettering rates and its resource alarms.

Implements: NFR-OBS-02, NFR-DAT-01

#### Scenario: Metrics older than the retention period

- **WHEN** a collected metric sample is older than 7 days
- **THEN** the metrics store deletes it

#### Scenario: Broker unreachable by the metrics collector

- **WHEN** the broker is down or restarting
- **THEN** the metrics collector records the broker target as down and keeps retrying on every interval
- **AND** collection resumes without manual action when the broker is back

### Requirement: Broker dashboard

A dashboard provisioned from the repository SHALL show the collected broker metrics. It SHALL be reachable only after logging in, with credentials injected at deployment.

Implements: NFR-OBS-02, NFR-SEC-02

#### Scenario: Queue and consumer metrics visible

- **WHEN** an operator opens the broker dashboard after logging in
- **THEN** it shows the depth and consumer count of `notification.core-events.v1`, `ticketing.core-events.v1` and their retry and dead-letter queues
- **AND** it shows the publish, acknowledgement and dead-lettering rates and whether a resource alarm is raised

#### Scenario: Dashboard provisioned from the repository

- **WHEN** the stack is deployed on a host with no observability data
- **THEN** the data sources and the broker dashboard exist without any manual setup

#### Scenario: Dashboard access without login

- **WHEN** someone opens the dashboard without logging in, or with wrong credentials
- **THEN** no dashboard or metric is shown
- **AND** the committed configuration contains no dashboard or alert-delivery password

### Requirement: Broker failure alerts

The deployment SHALL raise `BrokerDown` (no broker metrics for 2 min), `BrokerResourceAlarm` (memory or disk alarm for 1 min), `QueueGrowing` (primary queue above 1000 ready messages for 10 min), `ConsumerMissing` (a deployed consumer's primary queue without consumers for 2 min) and `DeadLetteredMessages` (a dead-letter queue holding a message for 1 min).

Implements: NFR-OBS-05, NFR-AVL-04

#### Scenario: Broker resource alarm

- **WHEN** the broker raises its memory or disk alarm and keeps it for 1 minute
- **THEN** a `BrokerResourceAlarm` alert naming the alarm is sent

#### Scenario: Dead-lettered event raises an alert

- **WHEN** an event reaches `notification.core-events.v1.dlq` and stays there for 1 minute
- **THEN** a `DeadLetteredMessages` alert naming that queue is sent to the team's email
- **AND** when the queue is emptied, a resolution notice is sent

#### Scenario: Consumer stops

- **WHEN** `notification-worker` stops consuming and nothing reconnects for 2 minutes
- **THEN** a `ConsumerMissing` alert naming `notification.core-events.v1` is sent

#### Scenario: Consumer restarts quickly

- **WHEN** `notification-worker` exits and is restarted, reconnecting within 2 minutes
- **THEN** no `ConsumerMissing` alert is sent

#### Scenario: Queue without a deployed consumer grows

- **WHEN** `ticketing.core-events.v1` has no consumer and holds more than 1000 ready messages for 10 minutes
- **THEN** a `QueueGrowing` alert naming that queue is sent
- **AND** no `ConsumerMissing` alert is sent for it

#### Scenario: Broker down and back

- **WHEN** the broker stops and stays down for 2 minutes
- **THEN** a `BrokerDown` alert is sent
- **AND** when the broker restarts and its metrics are collected again, a resolution notice is sent without manual action

#### Scenario: Observability stack down

- **WHEN** the metrics, alerting, dashboard or log services are stopped
- **THEN** consultation, ticketing, notification and event delivery keep working

### Requirement: Alert delivery

Every alert SHALL be delivered by email to the team's address, and a resolution notice SHALL be sent when its condition clears. The alerting configuration in the repository SHALL contain no credential.

Implements: NFR-OBS-05, NFR-SEC-02

#### Scenario: Email server unreachable

- **WHEN** an alert fires while the email server is unreachable
- **THEN** the alert stays visible as firing in the alerting service
- **AND** delivery is retried until the email server accepts it or the alert resolves

#### Scenario: Email relay that needs no login

- **WHEN** the email username is empty and the email password is set but empty
- **THEN** alerts are sent without logging in to the email server
- **AND** the deployment does not fail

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

### Requirement: Alert email links open Grafana

Every link in an alert email SHALL open in the dashboard service (Grafana), at the address the team reaches it on,
configured per environment: its list of alerts and, for each alert, the dashboard that shows its data.

Implements: NFR-OBS-05, NFR-DEP-05, NFR-DEP-06

#### Scenario: Button opens the alert list

- **WHEN** an alert fires and its email is delivered
- **THEN** the email's main link opens the list of alerts in the dashboard service, at the configured address
- **AND** the firing alert appears in that list

#### Scenario: Each alert links to its dashboard

- **WHEN** an email reports a broker alert or a service error alert
- **THEN** each alert in it links to the dashboard that shows its data at the configured address: the services
  dashboard for a service error alert, the broker dashboard for a broker alert
- **AND** the email contains no link to the alerting service or the metrics service

#### Scenario: Resolution notice

- **WHEN** an alert's condition clears and its resolution notice is delivered
- **THEN** the notice carries the same links, at the configured address

#### Scenario: Address not configured

- **WHEN** the environment does not set the dashboard service's address
- **THEN** the alerting service starts and the deployment does not fail
- **AND** alerts are still delivered, with links to the dashboard service on the local host

#### Scenario: Address changed and deployed

- **WHEN** the dashboard service's address changes in the environment and the stack is deployed
- **THEN** the alerting service sends its next emails with links at the new address, without a manual step
- **AND** its silences and its record of sent notifications are kept

#### Scenario: Invalid alert email configuration

- **WHEN** a change makes the alerting configuration or its email template invalid
- **THEN** the pipeline fails before any deployment, naming the error
