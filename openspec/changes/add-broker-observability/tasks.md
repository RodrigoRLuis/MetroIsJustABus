# Tasks

## 1. Decision and configuration groundwork

- [x] 1.1 Write `docs/adr/014-observability-stack.md`. It records the team decision of 2026-12-08 (self-hosted on the VM, email alerts), the choice of Prometheus, Alertmanager, Grafana, Loki and Alloy with the alternatives from TD-001, the new observability-only paths, and the Docker-socket risk. Then propose to the team that `openspec/config.yaml` drop "production observability stack" from its open decisions; the team edits it, not the agent. Verify: the ADR exists, cites NFR-OBS-01/02/05, and is linked from design.md TD-001 (Refs: NFR-OBS-01, NFR-OBS-02, NFR-OBS-05, TD-001)
- [x] 1.2 Add `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_PORT`, `ALERT_EMAIL_TO`, `ALERT_EMAIL_FROM`, `ALERT_SMTP_HOST`, `ALERT_SMTP_USER` and `ALERT_SMTP_PASSWORD` with dummy values to `.env.example`. Verify: `test_nfr_sec_02_observability_variables_listed_with_dummy_values` in `tests/test_observability_config.py` passes (Refs: NFR-SEC-02, NFR-DEP-03, TD-004, TD-006)
- [ ] 1.3 Check that Docker Compose supports inline `configs.content` and environment `secrets` (2.23 or later) on the CI runner, and ask a team member to run `docker compose version` on the VM. Verify: both versions recorded in `review.md`; if either is older, switch TD-004 to its documented fallback before task 2.4 (Refs: NFR-DEP-03, TD-004)

## 2. Broker metrics and alerts

- [x] 2.1 Start the integration Compose project with the real topology, consume nothing, publish one event and reject one into `notification.core-events.v1.dlq`. Then record the exact per-queue metric names and labels from `/metrics/detailed?vhost=/&family=queue_coarse_metrics&family=queue_consumer_count`, and the alarm and global counter names from `/metrics`. Verify: the sampled lines are in `review.md`, and TD-002 and TD-003 are updated if a name differs (Refs: NFR-OBS-02, TD-002)
- [x] 2.2 Add `infra/observability/prometheus/prometheus.yml` (jobs `rabbitmq` and `rabbitmq-queues`, 15 s interval, 10 s timeout, Alertmanager target, rule file) and the `prometheus` Compose service (pinned image, `--storage.tsdb.retention.time=7d`, `prometheus-data` volume, healthcheck on `/-/ready`, `mem_limit: 512m`, no published port). Verify: `test_nfr_obs_02_prometheus_scrapes_broker_totals_and_queues` and `test_nfr_dat_01_metrics_retained_seven_days` in `tests/test_observability_config.py` pass, and `promtool check config` passes in CI (Refs: NFR-OBS-02, NFR-DAT-01, TD-002, TD-009)
- [x] 2.3 Write `infra/observability/prometheus/alerts.yml` with the five rules of TD-003, using the names from 2.1, and `alerts.test.yml` with a firing and a non-firing case for each: `BrokerDown` after 2 min but not after a 1 min restart, `BrokerResourceAlarm`, `QueueGrowing` on `ticketing.core-events.v1` at 1001 messages for 10 min but not at 1000, `ConsumerMissing` for notification after 2 min, not for a restart under 2 min and never for ticketing, `DeadLetteredMessages` after 1 min, and resolution when each queue empties. Add a CI step that runs `promtool check rules` and `promtool test rules` from the pinned Prometheus image. Verify: that CI step passes, and so does `test_nfr_obs_05_consumer_missing_covers_only_deployed_consumers` in `tests/test_observability_config.py` (Refs: NFR-OBS-05, NFR-AVL-04, TD-003)
- [x] 2.4 Add the `alertmanager` Compose service with its configuration rendered by Compose `configs.content` from the `ALERT_*` variables, `ALERT_SMTP_PASSWORD` as a Compose secret read through `smtp_auth_password_file`, grouping by `alertname` and `queue`, `group_wait` 30 s, `repeat_interval` 4 h, `send_resolved: true`, the `alertmanager-data` volume, a healthcheck and `mem_limit: 128m`. Verify: `test_nfr_sec_02_alerting_config_has_no_credentials` passes; `docker compose --env-file .env.example config` renders the receiver without the password; `amtool check-config` passes on the rendered file (Refs: NFR-OBS-05, NFR-SEC-02, TD-004)

## 3. Central logs

- [x] 3.1 Add `infra/rabbitmq/conf.d/20-logging.conf` (`log.console.formatter = json`) and mount it read-only into the `rabbitmq` service. Verify: `test_nfr_obs_01_broker_logs_json_configured` passes, and after `docker compose up` the broker's `docker compose logs rabbitmq` lines parse as JSON with time, level and message (output in `review.md`) (Refs: NFR-OBS-01, TD-005)
- [x] 3.2 Add `infra/observability/loki/loki.yml` (single binary, filesystem storage, compactor retention 168 h) and `infra/observability/alloy/config.alloy` (Docker discovery through the read-only socket, labels `service` and `container`, push to Loki, positions in `alloy-data`), plus both Compose services with pinned images, healthchecks, volumes and `mem_limit` 512m and 256m. Verify: `test_nfr_obs_01_alloy_collects_every_compose_service` and `test_nfr_dat_01_logs_retained_seven_days` pass; on a local stack, a Loki query returns lines for `core`, `ticketing`, `notification`, `notification-worker`, `core-worker`, `web` and `rabbitmq` (Refs: NFR-OBS-01, NFR-DAT-01, TD-005, TD-009)
- [x] 3.3 Check log recovery: stop `alloy` and `loki`, make a request to core with a known `X-Correlation-Id`, check that core still answers, start them again, and find that line in Loki by `correlation_id`. Verify: commands and output recorded in `review.md` (Refs: NFR-OBS-01, NFR-AVL-02, TD-005)

## 4. Dashboard

- [x] 4.1 Add the `grafana` Compose service: pinned image, `${GRAFANA_PORT:-3000}:3000`, `GF_SECURITY_ADMIN_PASSWORD=${GRAFANA_ADMIN_PASSWORD:?...}`, anonymous access and sign-up disabled, `grafana-data` volume, healthcheck on `/api/health`, `mem_limit: 256m`. Add provisioned data sources for Prometheus, Loki and Alertmanager under `infra/observability/grafana/provisioning/`. Verify: `test_nfr_sec_02_grafana_requires_login_and_injected_password` passes; on a local stack, `curl -s -o /dev/null -w "%{http_code}" http://localhost:3000/api/dashboards/uid/broker` returns 401 without credentials and 200 with them (Refs: NFR-OBS-02, NFR-SEC-02, TD-006)
- [x] 4.2 Add the provisioned `Broker` dashboard JSON (fixed `uid: broker`), with these panels:
  - a queue table showing ready messages, unacked messages and consumers for all six queues,
  - publish, delivery, acknowledgement and dead-lettering rates,
  - broker alarms,
  - firing alerts,
  - a broker logs panel from Loki.

  Verify: `test_nfr_obs_02_dashboard_shows_all_consumer_queues` (parses the JSON and checks every queue and metric family is queried) passes, and a screenshot of the dashboard on a local stack is attached to `review.md` (Refs: NFR-OBS-02, TD-006)

## 5. Deployment waits for the broker

- [x] 5.1 Add `infra/deploy/check-containers.sh`. It reads `docker compose ps -a --format '{{.Service}} {{.State}} {{.Health}} {{.ExitCode}}'` from stdin and gets the defined services as arguments. It fails, naming the service, unless `rabbitmq`, `core-worker` and `notification-worker` are healthy and `rabbitmq-definitions` exited 0, skipping services not defined; with `--report` it only prints warnings. Verify: `test_nfr_obs_04_unhealthy_broker_fails_container_check`, `test_nfr_obs_04_failed_topology_load_fails_container_check`, `test_nfr_obs_04_unhealthy_worker_named`, `test_nfr_obs_04_service_missing_from_older_commit_skipped` and `test_nfr_obs_04_healthy_stack_passes` in `tests/test_deploy_checks.py` pass with fixture input (Refs: NFR-OBS-04, NFR-DEP-06, TD-007)
- [x] 5.2 Call the script from `probe()` in `deploy-production`, so failures go through the existing rollback. Print the unhealthy services' last 50 log lines. After a healthy deploy, run it with `--report` for `prometheus`, `alertmanager`, `grafana`, `loki` and `alloy`, emitting `::warning::` without failing. Raise the development CI health timeout to 180 s (Grafana's first start takes about 90 s; see review 4.1), and update ADR-006 point 5. Verify: `test_nfr_dep_06_production_probe_checks_broker_and_workers` in `tests/test_deployment_config.py` passes, and the PR's development deployment job passes (Refs: NFR-OBS-04, NFR-DEP-06, NFR-AVL-02, TD-007)

## 6. Dead-letter replay

- [x] 6.1 Implement `shared/platform_common/dlq_replay.py` per TD-008:
  - list mode by default, and `--replay` with optional `--event-id`;
  - `--consumer` validated by passive declare of its DLQ;
  - reads at most the message count taken at the start;
  - publishes to the default exchange with confirms and `mandatory=True`, keeping the body, `message_id`, `correlation_id`, `content_type` and persistence, without `expiration`, `retry_count` or the `x-death`/`x-first-death-*`/`x-last-death-*` headers;
  - acks a DLQ message only after its publish is confirmed;
  - 2 s connect and 30 s blocked timeouts, no retry;
  - exits 1 naming the `event_id`;
  - JSON logs without the URL.

  Verify: these unit tests in `tests/test_dlq_replay.py` pass with a fake channel: `test_nfr_com_05_replay_strips_expiration_and_retry_headers`, `test_nfr_com_05_replay_uses_default_exchange_to_own_primary_queue`, `test_nfr_com_06_list_mode_acks_nothing`, `test_nfr_rel_02_unconfirmed_replay_keeps_dlq_message_and_exits_1`, `test_nfr_rel_02_broker_unreachable_exits_1`, `test_nfr_com_05_unknown_consumer_rejected` and `test_nfr_com_05_reads_at_most_initial_message_count` (Refs: NFR-COM-05, NFR-COM-06, NFR-REL-02, TD-008)
- [x] 6.2 Add real-broker tests in `tests/integration/test_dlq_replay.py`:
  - `test_nfr_com_05_replay_reaches_own_consumer_only`: a dead-lettered `core.trip.cancelled` reaches `notification.core-events.v1` only.
  - `test_nfr_com_05_replayed_event_carries_no_retry_count`: an event the broker dead-lettered with `retry_count=4` reaches the primary queue without `retry_count`, `expiration` or the `x-death`/`x-*-death-*` headers. (Planned first as `..._does_not_expire`; dropped because the broker already removes `expiration` on dead-lettering, review.md 6.1.)
  - `test_nfr_com_06_list_keeps_dlq_order`.
  - `test_nfr_com_06_single_event_replay_keeps_others_in_order`.

  Verify: `python -m pytest -q -m integration tests/integration/test_dlq_replay.py` passes against CI's RabbitMQ (Refs: NFR-COM-05, NFR-COM-06, NFR-TST-02, TD-008)
- [x] 6.3 Add `test_nfr_com_06_replayed_event_applied_once` to `tests/integration/test_core_to_notification_events.py`: an event that notification already processed and that is still in its DLQ (the confirm-then-crash case) is replayed, and its effect stays recorded once. Verify: the test passes in CI (Refs: NFR-COM-06, NFR-TST-06, TD-008)

## 7. Runbook and documentation

- [x] 7.1 Write `docs/broker-operations.md`:
  - opening Grafana and reading the Broker dashboard;
  - one section per alert, saying what it means, how to inspect and how to recover. `QueueGrowing` on ticketing is expected until #38, and `BrokerResourceAlarm` recovery includes draining the ticketing queue;
  - inspecting, replaying and purging dead-lettered events with `dlq_replay`;
  - silencing an alert, and sending a test alert with `amtool`;
  - recovery after a broker or VM restart;
  - the SSH-tunnel fallback for reaching Grafana;
  - the rollback cleanup with `--remove-orphans`.

  In `docs/broker-topology.md`, replace "Nothing replays a dead-lettered message automatically" with a link to the replay section. Verify: every command in the runbook ran once against a local stack, recorded in `review.md` (Refs: NFR-OBS-05, NFR-AVL-04, NFR-COM-05, TD-003, TD-008)

## 8. Stack verification

- [x] 8.1 On a local full stack (`docker compose --env-file .env.example up -d`), with Alertmanager temporarily pointed at a local SMTP catcher, check four things:
  - stopping `notification-worker` for more than 2 min makes `ConsumerMissing` fire, and restarting it sends a resolution notice;
  - a rejected event makes `DeadLetteredMessages` fire, and replaying it with `dlq_replay` resolves it;
  - `docker compose restart rabbitmq` brings the broker, `core-worker` and `notification-worker` back to healthy with no manual step and no `BrokerDown`, and the notification consumer count returns to 1;
  - stopping all five observability services leaves `/health` of core, ticketing and notification `ready`.

  Verify: the Alertmanager API output (`/api/v2/alerts`), the caught emails and the health output are recorded in `review.md` (Refs: NFR-OBS-05, NFR-AVL-04, NFR-AVL-02, NFR-TST-06, TD-003, TD-007)
- [x] 8.2 Run the full suite and checks. Verify: `python -m ruff check`, `python -m pytest -m "not integration"`, the integration tests from 6.2 and 6.3, and `openspec validate add-broker-observability --strict` all pass; exit codes recorded in `review.md` (Refs: NFR-TST-01, NFR-TST-02, NFR-TST-09)
- [x] 8.3 Check that an empty `ALERT_SMTP_USER` and `ALERT_SMTP_PASSWORD` send alerts without login and start Alertmanager, as the team asked on 2026-12-09 in case DEI gives a relay. Verify: `test_nfr_obs_05_empty_smtp_user_sends_without_login` passes, and on the local stack a test alert reaches the SMTP catcher with both empty (Refs: NFR-OBS-05, TD-004)

## 9. Review

- [ ] 9.1 Write `review.md` in the change folder with every claim of tasks 1-8, each with its command, exit code and a PASS or DEFERRED verdict. Each DEFERRED claim gets its reason and follow-up. Expected deferrals: email delivery through the team's real SMTP account, the VM's Compose version, and Grafana reachable on the VM, all pending the team's inputs (Refs: NFR-OBS-01, NFR-OBS-02, NFR-OBS-04, NFR-OBS-05, NFR-AVL-04)

## Workflow follow-up

- Before merging: a team member adds `GRAFANA_ADMIN_PASSWORD` and the `ALERT_*` values to `/opt/metroisjustabus/.env` on the VM (design, Migration Plan step 1). Otherwise the production deploy rolls back.
- After the first production deploy: log in to Grafana on the VM and send a test alert, then update the DEFERRED claims in `review.md`.
- #38 adds `ticketing.core-events.v1` to `ConsumerMissing` and its rule test when the ticketing consumer ships.
- Archive with `/opsx:archive` as the last commit of the implementation PR, when a human asks.
