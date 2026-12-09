# service-observability Specification

## Purpose
Makes the running system visible to the team. Logs from every component are collected in one place, broker metrics are collected and shown in a dashboard, and alerts are raised for broker failure conditions. All of it is self-hosted with the deployment.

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
