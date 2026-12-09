# Spec Delta

## ADDED Requirements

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
