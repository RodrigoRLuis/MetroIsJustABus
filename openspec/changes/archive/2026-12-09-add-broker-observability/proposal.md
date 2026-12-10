# Proposal

## Why

Nobody can see what the broker is doing. The production deploy checks only the HTTP endpoints, so a release whose broker, topology load or event workers never came up still counts as healthy and stays live. No metrics are collected, logs exist only per container on the VM, and nothing raises an alert. This is a real gap today: `ticketing.core-events.v1` receives every trip event and has no consumer yet (#38), so it grows unbounded, and nobody would notice until a broker resource alarm blocked core's publishing and stopped notification's events too. Dead-lettered events can be inspected and purged, but the runbook has no safe way to replay them. A plain move (shovel or the management UI) is not enough: an event that used up its retries still carries `retry_count: 4`, so if the consumer fails on it again it goes straight back to the DLQ with no retry at all.

The team decided (2026-12-08) to run the observability stack on the production VM itself rather than on an external service, and to send alerts by email. That resolves the open decision "production observability stack" in the project context, which this change records as ADR-014.

Requirements: NFR-OBS-01 (Must), NFR-OBS-02 (Must), NFR-OBS-04 (Must), NFR-OBS-05 (Should), NFR-AVL-04 (Should), NFR-DEP-06 (Must), NFR-DAT-01 (Must), NFR-COM-06 (Must), NFR-COM-05 (Must), NFR-REL-02 (Must), NFR-SEC-02 (Must), NFR-AVL-02 (Must)

## What Changes

- **Observability stack in Compose (ADR-014)**: new services `prometheus`, `alertmanager`, `grafana`, `loki` and `alloy`, all self-hosted on the VM with pinned image versions, `restart: unless-stopped`, healthchecks, named volumes and 7-day retention. Configuration is versioned under `infra/observability/`.
- **Broker metrics**: Prometheus scrapes RabbitMQ's built-in `rabbitmq_prometheus` endpoint (already enabled in the image): broker totals, resource alarms, and per-queue ready and unacknowledged messages and consumer counts.
- **Broker dashboard**: a provisioned Grafana dashboard showing the depth and consumer count of every consumer's primary, retry and dead-letter queue, publish, delivery and acknowledgement rates, dead-lettered messages, and broker alarms. Grafana is the only observability service published on the host, behind a login whose admin password comes from the environment.
- **Central logs**: Alloy ships the log output of every Compose container to Loki, labelled by service, so all component logs are searchable in Grafana. RabbitMQ is switched to JSON console logs.
- **Alerts**: Prometheus alert rules, delivered by Alertmanager to the team's email:
  - the broker is down,
  - a broker resource alarm is raised,
  - a primary queue keeps growing,
  - a deployed consumer has no consumer attached,
  - a dead-letter queue holds messages.

  The missing-consumer alert covers notification only until ticketing's consumer ships with #38. The ticketing queue stays uncapped, and its growth alert stays on.
- **Deployment waits for the broker**: the production deploy's probe also requires `rabbitmq`, `core-worker` and `notification-worker` to be healthy and `rabbitmq-definitions` to have exited 0, so a broken broker triggers the existing rollback. The development deployment already waits for every container's healthcheck. The observability services are reported after a production deploy but do not gate it.
- **DLQ replay tool**: `python -m platform_common.dlq_replay`, run from the core image. It lists dead-lettered events without changing them. On request it replays all of them or one `event_id` to its own consumer's primary queue only, without `expiration`, `retry_count` or `x-death`. It uses publisher confirms and removes each message from the DLQ only after the broker confirms its replay.
- **Operational runbook**: `docs/broker-operations.md` covers:
  - opening the dashboard, and what each alert means and how to recover from it,
  - inspecting, replaying and purging dead-lettered events,
  - recovery after a broker or VM restart.

Out of scope: a staff tab in the web app showing metrics or alerts (it would need a new communication path and is a deferred analytics dashboard; it can be raised as its own issue), application metrics for core, ticketing and notification (they can reuse this stack later), a length limit on consumer queues, and the ticketing consumer itself (#38).

## Capabilities

### New Capabilities

- `service-observability`: central collection of logs, collection and dashboards of broker metrics, and alerting on broker failure conditions. It is the project's observability stack, and later component metrics extend it.

### Modified Capabilities

- `platform-foundation`: adds a safe, operator-run replay of dead-lettered events to their own consumer.
- `delivery-pipeline`: adds deployment validation that waits for the broker, the topology load and the event workers, in development and production.

## Impact

- **Owning components**: `infra` owns the observability stack and broker configuration (`service-observability`), and the deploy validation (`delivery-pipeline`). `core`'s image carries the replay tool, which lives in `shared/platform_common` (`platform-foundation`). No application behaviour of web, core, ticketing or notification changes.
- **Code**: new `shared/platform_common/dlq_replay.py`.
- **Contracts**: none. Event schemas and the envelope are unchanged. Replay republishes the original body.
- **Events and broker**: no new event. `infra/rabbitmq/` gets a logging config file that turns on JSON console logs. Topology and policies are unchanged.
- **Communication paths**: new observability-only paths (Prometheus scrapes the broker, Alloy reads container logs through the Docker socket, Grafana reads Prometheus and Loki, Alertmanager sends email over SMTP), recorded in ADR-014. No application path changes.
- **Migrations**: none.
- **Deployment configuration**: `docker-compose.yml` gets five services and their volumes. `.env.example` gets `GRAFANA_ADMIN_PASSWORD`, `ALERT_EMAIL_TO`, `ALERT_EMAIL_FROM`, `ALERT_SMTP_HOST`, `ALERT_SMTP_USER` and `ALERT_SMTP_PASSWORD`. Production values are injected into the VM's `.env` (ADR-008). `.github/workflows/ci-cd.yml` changes the production probe and adds rule and config checks.
- **Tests**: alert rule unit tests with `promtool test rules`, static configuration tests in `tests/`, unit tests for the replay tool, and a real-broker replay integration test in CI.
- **Documentation**: ADR-014 (observability stack), new `docs/broker-operations.md`, `docs/broker-topology.md` (points to replay instead of "nothing replays"), and ADR-006 (the probe now covers the broker).
- **Team inputs still open**: the SMTP account used to send alerts, and the VM's spare memory. See design, Open Questions.
- **Related issues**: delivers #66 (FEAT-BRK-04). #38 enables the ticketing missing-consumer alert.
