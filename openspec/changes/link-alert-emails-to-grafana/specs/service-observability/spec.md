## ADDED Requirements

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
