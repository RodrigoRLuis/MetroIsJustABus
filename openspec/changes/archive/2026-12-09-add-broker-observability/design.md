# Design

## Context

See proposal.md - Why. Current state, as found in the repository on 2026-12-09:

- `rabbitmq:4-management-alpine` runs RabbitMQ 4.4.0 with `rabbitmq_management` and `rabbitmq_prometheus` already enabled (`/etc/rabbitmq/enabled_plugins`). Metrics are served on port 15692 inside the `app` network, and no port is published. Logs go to the console in text format (`conf.d/10-defaults.conf`).
- The broker's Compose healthcheck runs `check_running` and checks that the configured user has permissions. `rabbitmq-definitions` loads the topology once the broker is healthy. `core-worker` and `notification-worker` are healthy only while their heartbeat file is fresh (15 s).
- Development CI (`container-build-and-deploy-check`) already waits until every container with a healthcheck reports `healthy`, and checks that `rabbitmq-definitions` exited 0. The production `probe()` in `deploy-production` checks only web `/health` and each backend's `/health` and `/version`. The core and notification APIs deliberately do not depend on the broker, so a dead broker passes that probe.
- A retry copy made by `notification/worker.py` carries `expiration` (1-8 s) and `retry_count`. After the fourth retry the worker rejects that copy. On dead-lettering, RabbitMQ removes `expiration` (keeping it as `x-death[0].original-expiration`) but keeps `retry_count: 4` and adds the `x-death`/`x-first-death-*`/`x-last-death-*` headers (verified on 2026-12-09 against the real topology, review.md 6.1). Moved as it is into the primary queue, the event has no retry left: the worker's next failure rejects it straight back into the DLQ.
- `ticketing.core-events.v1` has no consumer until #38. Production keeps adding trip events to it.
- Production is one VM running the whole Compose stack, deployed by a self-hosted runner (ADR-006), with secrets only in its `.env` (ADR-008). The VM is behind the university network.
- The team decided on 2026-12-08: self-hosted on the VM, alerts by email, ticketing queue uncapped with its depth alert on and its missing-consumer alert off until #38.

## Goals / Non-Goals

**Goals:**

- Every alert condition can be tested in CI without a running stack or real waiting.
- The observability services can never take down or starve an application service.
- No credential in the repository. A fresh VM gets the dashboard, data sources and alert rules from the repository alone.

**Non-Goals:**

- Application metrics (HTTP latency, outbox lag) for core, ticketing and notification. The stack is ready for them, but they belong to each component's own change.
- High availability of the observability stack, or keeping metrics and logs longer than 7 days.
- Automatic DLQ redrive.

## Decisions

### TD-001: Prometheus, Alertmanager, Grafana, Loki and Alloy as Compose services on the VM ([ADR-014](../../../docs/adr/014-observability-stack.md))

**Requirements:** NFR-OBS-01, NFR-OBS-02, NFR-OBS-05, NFR-DEP-03.

Five services join `docker-compose.yml`, each with a pinned image tag, `restart: unless-stopped`, a healthcheck, a named volume where it keeps state, and a memory limit:

```
                 +-------------------- app network ----------------------+
 rabbitmq:15692 <--scrape 15 s-- prometheus --rules--> alertmanager --SMTP--> team email
                                     ^                      ^
 docker.sock (ro) --> alloy --push--> loki                  |
                                     ^                      |
              host :3000 --> grafana +-- queries ------------+
                 +--------------------------------------------------------+
```

Configuration lives in `infra/observability/{prometheus,alertmanager,grafana,loki,alloy}/` and is mounted read-only. Loki's image has no shell or HTTP client, so it has no container healthcheck: Prometheus scrapes its `/metrics` (job `loki`) and the deploy report checks that it is running. This adds technologies and a project-wide stack, and it resolves the open decision "production observability stack", so it needs ADR-014. ADR-014 also records the new observability-only paths, which carry no application data or events.

Alternatives considered:
- **Hosted service (Grafana Cloud or similar):** rejected by the team. It adds an external account, outbound credentials and a dependency outside the project's control.
- **Management UI plus a cron script:** no central logs (NFR-OBS-01), and alerting would be custom code to write and test. It doesn't serve the components' later metrics either.
- **Grafana-managed alerting instead of Prometheus rules and Alertmanager:** one fewer container, and Grafana reads environment variables in its provisioning. Rejected because Grafana rules cannot be unit-tested offline. Prometheus rules can, with `promtool test rules`, which is the evidence for "alerts fire for the defined conditions".
- **Promtail, or the Docker Loki logging driver, instead of Alloy:** Promtail is end-of-life. The logging driver is a plugin installed on the host, so not reproducible from the repository, and if Loki is down it can block container logging.

### TD-002: Two broker scrape jobs: aggregated totals and per-queue details

**Requirements:** NFR-OBS-02.

- `rabbitmq` scrapes `/metrics`: broker-wide counters (`rabbitmq_global_messages_received_confirm_total`, `..._delivered_total`, `..._acknowledged_total`, `..._dead_lettered_*_total`), the resource alarms (`rabbitmq_alarms_*`), and `up` for `BrokerDown`.
- `rabbitmq-queues` scrapes `/metrics/detailed?vhost=/&family=queue_coarse_metrics&family=queue_consumer_count`, which gives ready and unacknowledged messages and the consumer count for each queue.

Interval 15 s, scrape timeout 10 s, retention `--storage.tsdb.retention.time=7d`. The exact per-queue metric names are checked against a broker with the real topology before the rules are written (task 2.1), because the test broker had no queues to sample.

Alternative: `/metrics/per-object` returns every metric for every object, much more than these six queues need. The aggregated endpoint alone has no per-queue values.

### TD-003: Alert rules and thresholds

**Requirements:** NFR-OBS-05, NFR-AVL-04.

| Alert | Expression (sketch) | `for` | Why this threshold |
|---|---|---|---|
| `BrokerDown` | `up{job="rabbitmq"} == 0` | 2m | Longer than a normal broker restart, so a deploy does not page |
| `BrokerResourceAlarm` | `max(rabbitmq_alarms_memory_used_watermark, rabbitmq_alarms_free_disk_space_watermark) == 1` | 1m | An alarm blocks every publisher: core's outbox stops |
| `QueueGrowing` | ready messages on `.*\.core-events\.v1` (primary only) `> 1000` | 10m | Normal backlog is near zero. 1000 events is far above any burst one change produces, and well below a memory risk |
| `ConsumerMissing` | consumers on `queue="notification.core-events.v1"` `== 0` | 2m | Longer than the worker's exit-and-restart cycle (retries of 1+2+4+8 s, then restart) |
| `DeadLetteredMessages` | ready messages on `.*\.dlq` `> 0` | 1m | Every dead-lettered event needs a human decision |

`ConsumerMissing` lists the deployed consumers' queues explicitly. #38 adds `ticketing.core-events.v1` when ticketing starts consuming. Rules live in `infra/observability/prometheus/alerts.yml`, and `alerts.test.yml` has one firing and one non-firing case for each rule. CI runs both through `promtool check rules` and `promtool test rules`, using the pinned Prometheus image.

Alertmanager groups by `alertname` and `queue`, with `group_wait` 30 s and `repeat_interval` 4 h, and sends resolution notices (`send_resolved: true`) to one email receiver. Alertmanager itself retries delivery while the email server is unreachable.

### TD-004: Alertmanager configuration rendered by Compose from the environment

**Requirements:** NFR-SEC-02, NFR-OBS-05.

Alertmanager cannot read environment variables from its configuration file. Compose renders `alertmanager.yml` as a Compose `configs` entry with inline `content` from `ALERT_SMTP_HOST`, `ALERT_SMTP_USER`, `ALERT_EMAIL_FROM` and `ALERT_EMAIL_TO`. The password goes in as a Compose secret, read through `smtp_auth_password_file`, so it never appears in a rendered file or in `docker inspect`. `.env.example` has dummy values. In CI the receiver points at an unreachable dummy host, which only produces delivery errors in Alertmanager's log.

An empty `ALERT_SMTP_USER` sends without logging in, for a relay that needs none: Alertmanager reads the password file only when a username is set. An empty `ALERT_SMTP_PASSWORD` is fine, and Compose then creates no secret file. The variable must still be present in `.env`, because Compose refuses to start a service whose environment secret names an unset variable, which would fail the deploy. `.env.example` and the runbook say so.

Alternatives: a shell entrypoint that substitutes placeholders (breaks on passwords with special characters, and adds a script to maintain); a committed config with the address (puts team contact data in git, and still needs a way to inject the password).

### TD-005: Central logs through Alloy reading the Docker socket

**Requirements:** NFR-OBS-01, NFR-DAT-01, NFR-AVL-02.

Alloy discovers containers through `/var/run/docker.sock`, mounted read-only, and labels each stream with `service` (the Compose service name) and `container`. It pushes to Loki and keeps its read positions in a volume, so after a restart it continues from where it stopped, as long as Docker still keeps those lines. Loki runs single-binary with filesystem storage and compactor retention of 168 h. Application JSON lines go in unchanged, so Grafana can filter on `correlation_id` with `| json`. RabbitMQ gets `infra/rabbitmq/conf.d/20-logging.conf` with `log.console.formatter = json`, mounted next to the image's `10-defaults.conf`.

Docker's own `json-file` logs stay as they are, so `docker compose logs` keeps working when Loki is down, and no component waits on Loki.

### TD-006: Grafana is the only published service, behind a login

**Requirements:** NFR-OBS-02, NFR-SEC-02.

Grafana publishes `${GRAFANA_PORT:-3000}:3000`, with anonymous access and sign-up disabled, and admin user `admin` whose password comes from `GRAFANA_ADMIN_PASSWORD`. Compose refuses to start without that variable (`:?`), like the database passwords. This is stricter than the `ALERT_*` defaults (TD-004) on purpose: a missing alert setting only stops emails, but a default here would publish an admin login with a known password on the host. So every env file, including the VM's, must set it, or every `docker compose` command fails; the runbook says so. Data sources (Prometheus, Loki, Alertmanager) and the `Broker` dashboard are provisioned from `infra/observability/grafana/provisioning/`. Prometheus, Alertmanager and Loki are reachable only inside the `app` network. Their alerts and silences are viewed in Grafana through the Alertmanager data source.

The dashboard starts from RabbitMQ's published "RabbitMQ-Overview" panels, cut down to the panels the requirement names, plus a table of all six queues with ready, unacked and consumer columns. Its JSON is committed with a fixed `uid` so links in the runbook stay stable.

### TD-007: Deployment probes check container health for the broker and the workers

**Requirements:** NFR-OBS-04, NFR-DEP-06, NFR-AVL-04.

The production `probe()` gains a container check in the same loop. `rabbitmq`, `core-worker` and `notification-worker` must report `Health` `healthy` in `docker compose ps --format json`, and `rabbitmq-definitions` must be `exited` with code 0. Services that the deployed commit's compose file does not define (`docker compose config --services`) are skipped, so a rollback to a commit from before `core-worker` still probes correctly. On failure the job prints the unhealthy services' state and their last 50 log lines. On success it prints the observability services' health and emits `::warning::` for any that are not healthy, without failing the job (Invariant 7).

Development CI needs no new step: its loop already waits for every container with a healthcheck, and TD-001 gives the new services healthchecks. Its timeout grows from 60 s to 180 s, because five more images start and Grafana's first start on a fresh volume takes about 90 s (measured 86 s locally); Grafana's healthcheck has a 120 s `start_period`.

Alternative: `docker compose up --wait`. Rejected because it waits for every service, which gates production on the observability stack, and it fails on the one-off migration and definitions containers in older Compose versions.

### TD-008: DLQ replay as a shared module run from the core image

**Requirements:** NFR-COM-05, NFR-COM-06, NFR-REL-02.

`shared/platform_common/dlq_replay.py`, run as

```
docker compose run --rm core-worker python -m platform_common.dlq_replay --consumer notification [--event-id <id>] [--replay]
```

uses the core image because it already has `pika` and `RABBITMQ_URL` (the broker user). It lives in `shared/` because a DLQ belongs to the broker topology, not to one consumer, and the same tool serves ticketing's DLQ after #38. `--consumer` accepts only names whose `<consumer>.core-events.v1.dlq` exists (passive declare).

```
open channel, confirm_delivery; n = message_count of DLQ at start
repeat n times: basic_get (no auto-ack)
   list mode or event_id mismatch -> keep unacked (printed in list mode)
   replay match -> basic_publish(exchange="", routing_key="<consumer>.core-events.v1",
                                 mandatory=True, same body, message_id, correlation_id,
                                 content_type, delivery_mode=2,
                                 headers minus retry_count/x-death/x-first-death-*/x-last-death-*,
                                 no expiration)
                   confirmed -> basic_ack(DLQ tag); log event_id, event_type, correlation_id
                   not confirmed / returned / connection lost -> exit 1 naming event_id
close channel -> every unacked message goes back to the DLQ
```

Reading at most the count taken at the start stops the tool from looping on messages that arrive while it runs. RabbitMQ returns unacked messages to their original position in a classic queue, so listing and single-event replay keep the DLQ's order. Timeouts match the dispatcher: 2 s per connection attempt, 30 s blocked. It does not retry: the operator runs it again, and a duplicate from a confirm-then-crash is absorbed by the consumer's `event_id` deduplication (NFR-COM-06). Publishing through the default exchange is the same reason as the retry policy: through `core.events.v1` a trip event would reach the other consumer again.

The tool also drops `expiration`, although the broker already removes it on dead-lettering, so a message dead-lettered some other way cannot expire again after a replay.

Alternatives: a shovel or the management UI's "move messages" (keeps `retry_count` and the dead-letter headers, so the replayed event gets no retry); `rabbitmqadmin` (no way to change properties per message).

### TD-009: Resource limits and retention for the observability services

**Requirements:** NFR-DAT-01, NFR-AVL-01, NFR-AVL-02.

| Service | `mem_limit` | State | Retention |
|---|---|---|---|
| prometheus | 512m | `prometheus-data` | 7 days |
| loki | 512m | `loki-data` | 7 days (compactor) |
| grafana | 256m | `grafana-data` (users, preferences) | until the volume is removed; dashboards come from git |
| alloy | 256m | `alloy-data` (read positions) | positions only |
| alertmanager | 128m | `alertmanager-data` (silences, notification log) | Alertmanager default, 120 h |

The limits cap the stack at about 1.6 GB, so it cannot take memory from the application under pressure. Seven days covers the evaluation period with room to spare. Metrics and logs are operational data, never a record of business history (Invariant 9 does not apply), so expiring them loses nothing the system owns.

### Interactions

| From -> to | Sync/async | Timeout and retries | When the target is down | Duplicates |
|---|---|---|---|---|
| prometheus -> rabbitmq `:15692` | Sync pull, because the broker already serves it | 10 s scrape timeout, next try in 15 s | `up=0` -> `BrokerDown` after 2 min | Not applicable (gauges and counters) |
| prometheus -> alertmanager | Async push of alerts | Built-in retry with backoff | Alerts stay firing in Prometheus | Alertmanager deduplicates by labels |
| alertmanager -> SMTP | Async | Retried until delivered or resolved | Alert visible in Grafana; error in the logs | Notification log prevents a resend within `repeat_interval` |
| alloy -> docker.sock, loki | Async push | Built-in backoff | Lines wait in Docker's log files | Possible after a restart; harmless for logs |
| grafana -> prometheus, loki, alertmanager | Sync query | 30 s query timeout | Panel shows an error, other panels still work | Not applicable |
| dlq_replay -> rabbitmq | Sync AMQP with confirms | 2 s connect, 30 s blocked, no retry | Exit 1, DLQ unchanged | Consumer deduplicates on `event_id` |

No `contracts/` file changes. None of these paths carries an application request or event between components.

## Risks / Trade-offs

- [The Docker socket gives Alloy effectively root on the VM] → Read-only mount, a pinned official image, and no published port. Recorded in ADR-014. The alternative of mounting the log directory has the same trust level.
- [`QueueGrowing` fires for ticketing until #38, because nothing consumes that queue] → Intended by the team decision. The runbook says so, and the alert repeats only every 4 h. Once #38 deploys its consumer, the backlog drains.
- [Per-queue metric names differ from the sketch] → Task 2.1 samples them from a broker with the real topology, and the rule tests use those names.
- [The VM runs out of memory or disk] → Memory limits (TD-009), 7-day retention, and disk usage printed after each deploy (already done). Open question below.
- [A broker alarm blocks the dispatcher before anyone reads the email] → `BrokerResourceAlarm` fires after 1 min, and the runbook gives the recovery (free disk or memory, drain the ticketing queue if it is the cause).
- [Compose `configs.content` needs Docker Compose 2.23 or later] → Task 1.3 checks the version on the VM and the CI runner. If it is too old, the fallback is a Compose secret holding the whole rendered file, written by the deploy job from the VM's `.env`.
- [Older rollback target without the new services] → Containers of services the older compose file does not define keep running (no `--remove-orphans`), which is harmless. The runbook gives the cleanup command.

## Migration Plan

1. **Before merging:** add `GRAFANA_ADMIN_PASSWORD` and the `ALERT_*` variables to `/opt/metroisjustabus/.env` on the VM (ADR-008). Without `GRAFANA_ADMIN_PASSWORD`, Compose refuses to start, the probes fail, and ADR-006 rolls back.
2. **Merge to `main`:** the deploy job runs `docker compose up --build -d`. The broker is recreated once to pick up its new logging config, a short broker restart that the workers and the outbox already absorb. The new services start with empty volumes, and Grafana provisions its data sources and dashboard.
3. **Verify:** log in to Grafana, check that the dashboard shows the six queues, and send a test alert through Alertmanager (`amtool alert add` inside the container, as the runbook describes).
4. **Rollback:** the existing ADR-006 path returns to the previous commit. The observability containers may keep running, which is harmless. To remove them: `docker compose up -d --remove-orphans`, and optionally remove their five volumes. No application data, migration or event is affected, so nothing needs to be restored.

## Open Questions

- **Which SMTP account sends the alerts** (team Gmail app password, university SMTP, ...). Only the values in the VM's `.env` depend on it. Until it is set, alerts are visible in Grafana but not emailed.
- **Spare memory and disk on the VM.** If it cannot fit about 1.6 GB more, lower the limits and the retention. The design stays the same.
- **Access to Grafana:** we assume team members reach port 3000 on the VM through the university network or VPN. If not, an SSH tunnel is the documented fallback, with no change to the stack.
