# Review: add-broker-observability

Evidence for each task, appended as it is done. The format is Claim, Command, Exit code, Verdict, with a reason for
every DEFERRED claim.

## 1.1 ADR-014

- **Claim:** `docs/adr/014-observability-stack.md` records the team decision of 2026-12-08, the stack and its
  alternatives, the observability-only paths and the Docker-socket risk. It cites NFR-OBS-01/02/05, and
  design.md TD-001 links to it.
- **Command:** `grep -o "NFR-OBS-0[125]" docs/adr/014-observability-stack.md | sort -u; grep -c "014-observability-stack.md" openspec/changes/add-broker-observability/design.md`
- **Exit code:** 0 (output `NFR-OBS-01 NFR-OBS-02 NFR-OBS-05` and `1`)
- **Verdict:** PASS
- **Open decision closed:** on 2026-12-09 the team asked this PR to remove "Production observability stack" from
  the open decisions in `openspec/config.yaml`; "production infrastructure tooling" stays.
- **Number:** written as ADR-010. On 2026-12-09 `main` had 010 to 013 (012 came with #131), so it is
  ADR-014 (the file's `Number:` line says so).

## 1.2 / 1.3 and 2.1 Metric names sampled from the real topology

- **Claim (2.1):** the broker with the real topology (`broker-obs-sample` integration project: definitions loaded,
  one `core.trip.cancelled` published, the notification copy rejected without requeue) serves the names that
  TD-002 and TD-003 use:
  - per queue (`/metrics/detailed?vhost=/&family=queue_coarse_metrics&family=queue_consumer_count`):
    `rabbitmq_detailed_queue_messages_ready{vhost,queue}`, `rabbitmq_detailed_queue_messages_unacked`,
    `rabbitmq_detailed_queue_messages` and `rabbitmq_detailed_queue_consumers`. Sample:
    `...messages_ready{queue="notification.core-events.v1.dlq"} 1` and
    `...messages_ready{queue="ticketing.core-events.v1"} 1`.
  - broker (`/metrics`): `rabbitmq_alarms_memory_used_watermark`, `rabbitmq_alarms_free_disk_space_watermark`,
    `rabbitmq_global_messages_received_total`, `..._received_confirm_total`, `..._delivered_total`,
    `..._acknowledged_total` and `..._dead_lettered_rejected_total` (1 after the reject).
- **Finding:** `rabbitmq_global_messages_dead_lettered_expired_total` also counts every normal retry, because a
  retry queue dead-letters expired messages back to its primary queue. The dashboard's dead-letter rate therefore
  uses `..._dead_lettered_rejected_total`, which counts arrivals in a DLQ. TD-002 and TD-003 need no change.
- **Command:** `docker exec broker-obs-sample-rabbitmq-1 sh -c 'wget -qO- "http://localhost:15692/metrics/detailed?vhost=/&family=queue_coarse_metrics&family=queue_consumer_count"; wget -qO- http://localhost:15692/metrics'`
- **Exit code:** 0
- **Verdict:** PASS

## 1.2 Environment variables

- **Claim:** `.env.example` lists `GRAFANA_PORT`, `GRAFANA_ADMIN_PASSWORD`, `ALERT_EMAIL_TO`, `ALERT_EMAIL_FROM`,
  `ALERT_SMTP_HOST`, `ALERT_SMTP_USER`, `ALERT_SMTP_PASSWORD` and `ALERT_SMTP_REQUIRE_TLS`, all with dummy values.
- **Command:** `python -m pytest -q tests/test_observability_config.py::test_nfr_sec_02_observability_variables_listed_with_dummy_values`
- **Exit code:** 0 (part of the `11 passed` run below)
- **Verdict:** PASS
- **Deviation recorded:** `ALERT_SMTP_REQUIRE_TLS` was added so a local SMTP catcher works for task 8.1. Only
  `GRAFANA_ADMIN_PASSWORD` is required (`:?`). The `ALERT_*` values default to an invalid host and addresses, so
  values missing on the VM stop the emails but never the deploy (Invariant 7, TD-007).

## 1.3 Docker Compose support for `configs.content` and environment secrets

- **Claim (local):** Docker Compose v5.6.0 renders the inline `alertmanager-config` and reads the
  `alert_smtp_password` secret from the environment. The rendered file has no password.
- **Command:** `docker compose version; docker compose --env-file .env.example config`, then a check that the
  rendered content does not contain `replace-with-smtp-password`
- **Exit code:** 0 (`password in rendered: False`)
- **Verdict:** PASS for the local machine.
- **Claim (GitHub runner):** on the PR's CI run 48409858697 (commit 58d316c, `ubuntu-latest`), the
  "Container Build & Development Deployment" job passed "Validate Compose configuration", "Deploy to development
  environment" and "Verify service readiness and health probes". So the runner's Compose renders the inline
  `alertmanager-config`, starts Alertmanager with the environment secret, and every observability service with a
  healthcheck reports healthy. The CI does not print `docker compose version`, so the exact number is not
  recorded; the behaviour TD-004 depends on is what the run proves.
- **Command:** `GET /repos/RodrigoRLuis/MetroIsJustABus/actions/runs/48409858697/jobs` (job and step conclusions)
- **Exit code:** 0 (all steps `success`)
- **Verdict (runner):** PASS
- **Claim (VM):** `dei-prod-vm` runs Docker Compose v5.8.1, newer than the 2.23 that TD-004 needs, so TD-004
  keeps its primary design. The VM also has room for the stack: 6.4 GiB of memory available against about
  1.6 GiB of new memory limits, and 12 GB free on the disk that holds `/opt` and `/var/lib/docker`.
- **Command (run by a team member on 2026-12-09):** `docker compose version; free -h;
  df -h /opt /var/lib/docker`
- **Exit code:** 0
- **Verdict (VM):** PASS

## 2.2 / 2.3 Prometheus configuration and alert rules

- **Claim:** the configuration is valid, all five rules pass their promtool unit tests (firing, quiet and
  resolved cases), and the tests catch a wrong rule. Widening `ConsumerMissing` to every primary queue made them
  fail at 3m and 4m.
- **Command:** `promtool check config prometheus.yml; promtool test rules alerts.test.yml` (pinned
  `prom/prometheus:v3.16.0`, exactly as the new CI step runs them); mutation run against a scratch copy
- **Exit code:** 0 and 0 (mutation run: `FAILED: alertname: ConsumerMissing, time: 3m`, as expected)
- **Verdict:** PASS
- **Live check:** on the local stack (`obs-local`), Prometheus has targets `rabbitmq`, `rabbitmq-queues` and
  `loki` all `up`, and `rabbitmq_detailed_queue_consumers` reports 1 for `notification.core-events.v1` and 0
  for the other five queues.
- **Static tests:** `test_nfr_obs_02_prometheus_scrapes_broker_totals_and_queues`,
  `test_nfr_dat_01_metrics_retained_seven_days` and
  `test_nfr_obs_05_consumer_missing_covers_only_deployed_consumers` pass
  (`python -m pytest -q tests/test_observability_config.py`, 11 passed, exit 0).
- **Fixed during the work:** the first version of the `BrokerDown` test expected the alert at 4m, when the series
  was already back up. The test was corrected, not the rule.

## 2.4 Alertmanager

- **Claim:** Compose renders the configuration from the environment, with the password read from a secret file,
  grouping by `alertname` and `queue`, `repeat_interval` 4h and `send_resolved`. `amtool` accepts it, and
  alertmanager runs healthy on the local stack.
- **Command:** `amtool check-config` on the rendered file (secret path pointed at a scratch file);
  `test_nfr_sec_02_alerting_config_has_no_credentials`
- **Exit code:** 0 (`SUCCESS ... 1 receivers`) and 0
- **Verdict:** PASS

## 3.1 / 3.2 Central logs

- **Claim:** the broker writes JSON lines with `time`, `level` and `msg`: 19 of its last 20 lines parsed as JSON.
  The exception is the `rabbitmq-server` start banner ("... completed with 4 plugins."), printed before the logger
  is configured. Alloy ships every container to Loki: on the local stack, Loki returned lines for `core`,
  `ticketing`, `notification`, `notification-worker`, `core-dispatcher`, `web` and `rabbitmq`.
- **Command:** `docker logs --tail 20 obs-local-rabbitmq-1 | python -c '<parse each line as JSON>'`; Loki
  `query_range` with `{service="<name>"}` for each service
- **Exit code:** 0
- **Verdict:** PASS
- **Static tests:** `test_nfr_obs_01_broker_logs_json_configured`, `test_nfr_obs_01_alloy_collects_every_compose_service`
  and `test_nfr_dat_01_logs_retained_seven_days` pass.
- **Deviation recorded (design TD-001 updated):** Loki's image is distroless (no shell, no HTTP client, no health
  flag), so it has no container healthcheck. Prometheus scrapes it (job `loki`, `up`), and the production report
  checks that it is running.

## 4.1 Grafana

- **Claim:** without credentials or with a wrong password, the dashboard API returns 401. With the injected
  password it returns 200. Anonymous access and sign-up are off.
- **Command:** `curl -o /dev/null -w "%{http_code}" http://localhost:3300/api/dashboards/uid/broker` without
  credentials, with `admin:wrong`, and with `admin:<GRAFANA_ADMIN_PASSWORD>`
- **Exit code:** 0 (`401`, `401`, `200`)
- **Verdict:** PASS
- **Static test:** `test_nfr_sec_02_grafana_requires_login_and_injected_password` passes.
- **Finding:** with the PC awake, a fresh Grafana 13.3.3 (256 MiB limit) first answered `/api/health` after 86 s,
  and a restart with an existing volume after 28 s. A first measurement of about 12 min was invalid: the PC was
  suspended (lid closed) during it. Because of that, Grafana's healthcheck has `start_period: 120s` and the
  development CI health wait is 180 s (TD-007 updated).
- **Observed, not caused by this change:** on a fresh `rabbitmq-data` volume, the broker's first boot crashed once
  with `.erlang.cookie: eacces` and was healthy after its automatic restart. The sample broker started before any
  change of this branch was also reported `unhealthy` on its first boot. Not investigated further here.

## 4.2 Broker dashboard

- **Claim:** the provisioned `Broker` dashboard (`uid: broker`) shows one table row per queue, with ready,
  unacked and consumers, for all six queues. It also shows broker up, the memory and disk alarms, firing
  alerts, ready messages and consumers per queue, and the publish, delivery, acknowledgement and
  dead-lettering rates.
- **Command:** open `http://localhost:3300/d/broker` on the local stack and take a screenshot
- **Exit code:** n/a (manual check)
- **Verdict:** PASS
- **Evidence:** ![Broker dashboard on the local stack](broker-dashboard.png)
- **Static test:** `test_nfr_obs_02_dashboard_shows_all_consumer_queues` passes.
- **Fixed during review:** the first screenshot showed each queue three times, one row per metric. Each table
  query returned a different `__name__`, so Grafana's `merge` transformation could not join them. Each query
  is now wrapped in `max by (queue) (...)`, so the three results share only the `queue` label and merge into one
  row per queue. The values in the screenshot match the topology: `ticketing.core-events.v1` holds 1 ready
  message and has 0 consumers until #38 adds the ticketing consumer.

## 3.3 Log recovery after a collector outage

- **Claim:** with `alloy` and `loki` stopped, core still answered (`GET /api/v1/trips?limit=1` returned 200).
  After both were started again, the line core wrote during the outage (`2026-12-09T15:52:45.878369Z`) was in Loki
  within about 3 s, and Loki parsed its JSON fields (`| json`).
- **Command:** `docker compose -p obs-local stop alloy loki`; `curl -H "X-Correlation-Id: obs-check-1796831565" http://localhost:8000/api/v1/trips?limit=1`;
  `docker compose -p obs-local start loki alloy`; Loki `query_range` with
  `{service="core"} |= "GET /api/v1/trips?limit=1" | json | correlation_id=""`
- **Exit code:** 0 (`core while loki down: 200`; line found)
- **Verdict:** PASS
- **Deviation:** the task planned to find the line by its `correlation_id`. The line was found by its content,
  because core's request access log (werkzeug) is written outside the request context, with
  `"correlation_id":""` and `"component":"unknown"`. That gap predates this change and is against NFR-OBS-03 and
  the platform-foundation observability requirement. The spec scenario here ("keeps its fields, including
  `correlation_id` when the component wrote one") still holds.
- **Follow-up:** a separate fix to core's (and the other backends') access logging, suggested as its own session.

## 5.1 Container check script

- **Claim:** `infra/deploy/check-containers.sh` fails, naming the service, when the broker is unhealthy or still
  starting, the topology load exited non-zero, a worker is unhealthy, restarting or missing. It skips services the
  deployed commit does not define, and in `--report` mode it only warns.
- **Command:** `python -m pytest -q tests/test_deploy_checks.py`
- **Exit code:** 0 (8 passed)
- **Verdict:** PASS
- **Live check:** against the real `docker compose ps` output of the `obs-local` stack it passed (exit 0) with all
  four gated services healthy, and the `--report` run reported all five observability services `ok`. With
  `docker compose stop rabbitmq` it failed (exit 1) with
  `unhealthy: rabbitmq (state=exited health=none exit=0)` and `unhealthy: core-dispatcher (... health=starting ...)`.

## 5.2 Production probe

- **Claim:** the production `probe()` gates on the four broker-side services through the checker. The checker is
  copied to `$RUNNER_TEMP` before the first probe, so a rollback probe still has it. On failure the probe names
  each unhealthy service with its last 50 log lines. After a healthy deploy the observability services are reported
  with `--report ... || true`. The development health wait is 180 s, and ADR-006 point 5 is updated.
- **Command:** `python -m pytest -q tests/test_deployment_config.py`; the workflow parses as YAML with no control
  characters; the name extraction (`sed -n 's/^unhealthy: \([^ ]*\).*/\1/p'`) printed `rabbitmq` and
  `core-dispatcher` for a fixture with both failing
- **Exit code:** 1 overall: 6 passed, including `test_nfr_dep_06_production_probe_checks_broker_and_workers`, and
  1 failed, `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`
- **Verdict:** PASS for this task's claim.
- **About the failing test:** it runs the unchanged key-generation step through `bash` and fails on this Windows
  machine before this change too: it is the fifth failure of the baseline run on `main` (2026-12-08). The step and
  the test are untouched by this branch (`git diff` has no `openssl` or key-step lines). CI on Linux is the
  reference.
- **DEFERRED:** a real production deploy using the new probe, which needs a merge. The PR's development
  deployment job passed on CI run 48409858697 (see 1.3).

## 6.1 DLQ replay tool (unit)

- **Claim:** `platform_common.dlq_replay`:
  - lists without acknowledging anything;
  - replays through the default exchange to the consumer's own primary queue, with confirms and `mandatory`;
  - keeps the body, `message_id`, `correlation_id`, `content_type` and persistence, and drops `expiration`,
    `retry_count` and the dead-letter headers;
  - acknowledges a DLQ message only after the broker confirms its replay;
  - exits 1 naming the `event_id` on a nack, a return or a lost connection;
  - exits 1 without the URL when the broker is unreachable;
  - rejects unknown consumers (exit 2), reads at most the initial message count, and exits 1 when `--event-id` is
    not found.
- **Command:** `python -m pytest -q tests/test_dlq_replay.py`
- **Exit code:** 0 (15 passed)
- **Verdict:** PASS
- **Finding: corrected design premise (artifacts updated, see below).** On the real topology, an event published
  with `expiration: 8000` and `retry_count: 4` and rejected without requeue reached the DLQ with
  `expiration: None`, `retry_count: 4`, `x-death[0].original-expiration: '8000'` and the `x-first-death-*` and
  `x-last-death-*` headers. RabbitMQ removes `expiration` on dead-lettering. The proposal, TD-008 and one spec
  scenario had claimed that a moved event would expire back into the DLQ within 8 s. That is wrong. The real
  reason for the tool is `retry_count: 4`: moved as it is, the event gets no retry on its next failure. The
  proposal (Why), design (Context, TD-008 alternatives), the spec scenario (now "Replayed event gets the full retry
  budget") and task 6.2 were corrected on 2026-12-09, with the user's agreement to proceed. The code needed no
  change.

## 6.2 / 6.3 DLQ replay against a real broker

- **Claim:** against RabbitMQ 4.4.0 with the declarative topology, where the broker's own dead-letter policy routes
  the rejected copies:
  - a replay reaches `notification.core-events.v1` only, and the other five queues stay empty;
  - the replayed event has no `retry_count`, `expiration` or dead-letter headers;
  - listing leaves the DLQ in its order;
  - replaying a single event leaves the others in the DLQ in order;
  - an event notification already applied, replayed from its DLQ, is recorded `duplicate` and its effect is
    stored once (`processed_events` holds it once, all three notification queues empty).
- **Command:** `TEST_POSTGRES_URL=... TEST_RABBITMQ_URL=amqp://...@127.0.0.1:5673/ python -m pytest -q -m integration tests/integration/test_core_to_notification_events.py tests/integration/test_dlq_replay.py`
  (disposable `postgres:17-alpine` and the `broker-obs-sample` integration broker)
- **Exit code:** 0 (12 passed: 4 new replay tests, the new `test_nfr_com_06_replayed_event_applied_once` and the
  7 existing end-to-end tests)
- **Verdict:** PASS
- **Fixed during the work:** the first run of `test_nfr_com_06_replayed_event_applied_once` failed because
  `caplog` also held the first worker run (`accepted`). The test now clears it before the replay. The behaviour
  was already correct (`accepted`, then `duplicate`).
- **CI:** "Backend Quality & Tests" passed on run 48409858697, with these tests against CI's RabbitMQ and Postgres.

## 7.1 Runbook

- **Claim:** `docs/broker-operations.md` covers the dashboard, one section per alert (anchors match the rules'
  `runbook` annotations), inspect, replay and purge, silencing, test delivery, recovery after a restart, the
  SSH-tunnel fallback and the rollback cleanup. `docs/broker-topology.md` links to its replay section.
- **Commands run once against the local stack (`obs-local`):**
  - `dlq_replay` list (exit 0, printed the dead-lettered event), `--replay` (exit 0, DLQ 1 → 0, primary 0 → 1),
    and `--consumer billing` (exit 2);
  - `rabbitmqctl purge_queue -p / notification.core-events.v1.dlq` (exit 0);
  - `amtool silence add/query/expire` (exit 0, silence created and expired);
  - `amtool alert add DeliveryTest` (exit 0, email received);
  - `rabbitmq-diagnostics -q alarms` ("no alarms", exit 0) and `rabbitmqctl list_queues -p / name messages`
    (exit 0).
  - Not run: `dc up -d --remove-orphans`, which would recreate the local test project, and the SSH tunnel, which
    needs the VM.
- **Verdict:** PASS
- **Corrections found by running the commands:**
  - A plain `up -d` does not recreate alertmanager when its rendered configuration changes; the runbook now says
    `--force-recreate`.
  - The `amtool` annotation needed inner quotes for Alertmanager's new matcher parser.
  - The core image must be rebuilt to contain the tool. The deploy's `up --build` does that.
  - The tool now sets pika's logger to WARNING, so its output shows only its own lines.

## 8.1 Stack verification (local, with a Mailpit SMTP catcher)

Alertmanager pointed at `mailpit:1025` with TLS off: only the scratch env file changed, through
`ALERT_SMTP_HOST`/`ALERT_SMTP_REQUIRE_TLS`/`ALERT_SMTP_USER`.

| Check | Observed | Verdict |
|---|---|---|
| Malformed event rejected by `notification-worker` → `DeadLetteredMessages` | DLQ depth 1 at about 16:14:56; alert active 16:16:06; email `[FIRING:1] DeadLetteredMessages notification.core-events.v1.dlq` 16:16:43 | PASS |
| `notification-worker` stopped at 16:14:56 → `ConsumerMissing` | active 16:17:06; email `[FIRING:1] ConsumerMissing notification.core-events.v1` 16:17:43 | PASS |
| Replay empties the DLQ → resolved | replay 16:21:10; email `[RESOLVED] DeadLetteredMessages` 16:21:43 | PASS |
| Worker restarted at 16:21:40 → resolved | email `[RESOLVED] ConsumerMissing` 16:22:43; consumers back to 1 | PASS |
| `docker compose restart rabbitmq` | rabbitmq, core-dispatcher and notification-worker healthy, and the notification consumer count back to 1, after 51 s with no manual step; no active alert (`/api/v2/alerts` = `[]`), so no `BrokerDown` | PASS |
| All five observability services stopped | core, ticketing and notification `/health` `ready`; web 200; `GET /api/v1/trips` 200 | PASS |
| Test alert delivery | `[FIRING:1] DeliveryTest` received, then `[RESOLVED] DeliveryTest` | PASS |

- **Covered offline only:** `BrokerDown` after 2 min, `BrokerResourceAlarm` and `QueueGrowing` (1000 messages for
  10 min) were not provoked live. Their firing, quiet and resolved cases are proved by `promtool test rules`
  (2.3).
- **DEFERRED:** delivery through the team's real SMTP account, pending which account to use (design, Open
  Questions). Follow-up: after the first production deploy, send the runbook's test alert.

## 8.2 Full suite and checks

- **Lint:** `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`, exit 0.
  **PASS**
- **Strict validation:** `openspec validate add-broker-observability --strict`, exit 0. **PASS**
- **Integration (new):** 6.2 and 6.3 tests, 12 passed, exit 0 (see 6.2/6.3). **PASS**
- **Unit suite:** `python -m pytest -m "not integration"`, exit 1: 813 passed, 7 failed on this Windows machine.
  - `tests/test_broker_topology.py::test_nfr_dep_03_declarative_topology_configuration` was caused by this change:
    it pinned the broker's volumes to the data volume only. The test's purpose is that no definitions are given
    to the broker at boot. The assertion now lists the logging mount and checks that it loads no definitions,
    and it passes (3 passed). **PASS**
  - The 6 others predate this change and are environment-specific: 5 in
    `notification/tests/test_event_contract.py` (contracts copied with `write_text()` without an encoding, so
    cp1252 on Windows, then read as UTF-8), and
    `tests/test_deployment_config.py::test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it` (the key
    step run through `bash`). `git diff --stat HEAD -- notification/ contracts/` is empty, and the key step and
    its test are not modified. **DEFERRED** to CI on Linux, which is the reference. A fix for the encoding bug is
    a separate change.
- **After merging `main` (cd610b6, then a31162b with #131 and #135):** lint exit 0; strict validation exit 0;
  `docker compose config` and `promtool test rules` exit 0. `python -m pytest -m "not integration"` on a31162b:
  1120 passed and the same 6 Windows-only failures as above (exit 1). They pass on CI run 48409858697 (Linux). `tests/integration/test_dlq_replay.py` and
  `tests/integration/test_core_to_notification_events.py`: 12 passed, exit 0. **PASS**
- **Full integration suite:** not run on this machine. On Windows each integration test applies every migration
  to new databases, and a run passed an hour without finishing. CI on Linux runs it on the PR.

## 8.3 Email relay without login

- **Claim:** with `ALERT_SMTP_USER=` and `ALERT_SMTP_PASSWORD=` both empty, Alertmanager starts healthy and
  sends without logging in: a test alert reached the Mailpit catcher, which accepts no login. Compose creates
  no secret file for an empty value, and Alertmanager does not read it without a username. With
  `ALERT_SMTP_PASSWORD` absent from the env file, `docker compose config` passes but `up` refuses to start
  Alertmanager (`environment variable "ALERT_SMTP_PASSWORD" required by secret ... is not set`), which would fail
  the deploy. `.env.example`, the runbook and TD-004 now say to keep the line, even empty.
- **Command:** `docker compose -p obs-local --env-file <env with both empty> up -d --no-deps --force-recreate
  alertmanager`, then `amtool alert add NoLoginTest ...` and the Mailpit API message count; the same `up` with the
  password line removed
- **Exit code:** 0 with both empty (1 email received); 1 with the password line removed
- **Verdict:** PASS
- **Static test:** `test_nfr_obs_05_empty_smtp_user_sends_without_login` passes. `smtp_require_tls` stays `true` by
  default, as the team asked for port 587.

## Merge of `main` (cd610b6, then a31162b) before the PR

- **#127 renamed `core-dispatcher` to `core-worker`.** The production probe, `tests/test_deploy_checks.py`,
  `tests/test_observability_config.py`, the runbook, ADR-006 and this change's proposal, design, spec and tasks
  now name `core-worker`. A rollback to a commit from before #127 skips `core-worker` as not defined. The
  evidence above that names `core-dispatcher` was recorded before the merge and is left as it was observed.
- **#127 removed the `dispatch` test helper.** `test_nfr_com_06_replayed_event_applied_once` publishes through
  the relay helper `publish`, like the tests next to it.
- **Conflict in `tests/test_deployment_config.py`:** both tests kept (`main`'s
  `test_nfr_obs_04_production_deploy_removes_renamed_services` and this change's probe test).
- **ADR renumbered to 014** (see 1.1).

## Follow-up: delivery through DEI's server in production (2026-12-11)

- **Claim:** production Alertmanager delivers alert emails through DEI's mail server, without a login and with no
  password stored on the VM.
- **What was found:**
  - The DEI helpdesk confirmed that hosts on DEI's internal network may relay through `smtp.dei.uc.pt`, so no
    service account is needed.
  - From a container on the VM, Python sent test emails through ports 25 and 587 without a login, and both
    arrived. Its STARTTLS negotiated `TLSv1.2 DHE-RSA-AES256-GCM-SHA384`.
  - Restricted to ECDHE, the handshake failed. Restricted to RSA key exchange, it succeeded
    (`AES256-GCM-SHA384`). Without STARTTLS, a test email was sent and arrived.
  - With `ALERT_SMTP_REQUIRE_TLS=true`, Alertmanager v0.35.1 logged `send STARTTLS command: remote error: tls:
    handshake failure`. Go's TLS library never had DHE, and Go 1.27 removed RSA key exchange. Setting
    `GODEBUG=tlsrsakex=1` stopped Alertmanager from starting (`removed GODEBUG "tlsrsakex"`), and that test
    was reverted.
- **Change:** in the VM's `.env`, `ALERT_SMTP_HOST=smtp.dei.uc.pt:587`, `ALERT_SMTP_USER=` and
  `ALERT_SMTP_PASSWORD=` empty, `ALERT_SMTP_REQUIRE_TLS=false`, and `ALERT_EMAIL_FROM` set to
  `MetroIsJustABus alerts <…>` on a team member's DEI mailbox. A sender that isn't a real DEI mailbox was refused
  with `553 5.3.0 ... User unknown`.
  The runbook and ADR-014 record the choice.
- **Command:** `dc up -d --force-recreate alertmanager`, then the runbook's `amtool alert add DeliveryTest3 ...`
- **Exit code:** 0. `dc ps alertmanager` showed `healthy`, and no `Notify attempt failed` was logged.
- **Verdict:** PASS. The `DeliveryTest3` email arrived at the team's address.

## Summary

| Task | Claim | Verdict |
|---|---|---|
| 1.1 | ADR-014 records the stack decision | PASS |
| 1.2 | Observability variables in `.env.example`, dummy values | PASS |
| 1.3 | Compose `configs.content` and env secrets supported | PASS locally (v5.6.0), on the VM (v5.8.1) and on the CI runner (run 48409858697) |
| 2.1 | Metric names sampled from the real topology | PASS |
| 2.2 | Prometheus scrapes broker totals and per-queue metrics, 7-day retention | PASS |
| 2.3 | Five alert rules fire, stay quiet and resolve as specified (promtool) | PASS |
| 2.4 | Alertmanager config rendered from env, no credential | PASS |
| 3.1 | Broker logs JSON | PASS |
| 3.2 | Every container's logs in Loki, 7-day retention | PASS |
| 3.3 | Logs written while the collector is down arrive after it restarts | PASS |
| 4.1 | Grafana requires login; password injected | PASS |
| 4.2 | Broker dashboard provisioned with every queue and metric; screenshot attached | PASS |
| 5.1 | Container check gates on broker, topology load and workers | PASS |
| 5.2 | Production probe uses it, rollback-safe; observability only reported | PASS; first real run DEFERRED to the PR and merge |
| 6.1 | Replay tool (unit) | PASS |
| 6.2 | Replay against a real broker: own queue only, no retry count, order kept | PASS |
| 6.3 | Replayed already-applied event recorded once | PASS |
| 7.1 | Runbook commands run once | PASS |
| 8.1 | Live alerts by email, resolution, broker restart recovery, app unaffected | PASS; real SMTP PASS on 2026-12-11 (follow-up above) |
| 8.2 | Lint, strict validation, suites | PASS; the full suite, including integration, passed on CI run 48409858697 |
| 8.3 | Empty SMTP user and password send without login and do not fail the deploy | PASS |

### Deferred claims and their follow-ups

| Deferred | Why | Follow-up, owner |
|---|---|---|
| Email through the team's real SMTP account | The VM's `.env` has DEI's server (port 587, STARTTLS, login) since 2026-12-09; it is used only after the deploy | Done on 2026-12-11: delivered through DEI's relay without login and without TLS (follow-up above) |
| Production probe in a real deploy | Runs only on merge to `main` | Watch the first `deploy-production` run after the merge |
| 6 unit tests failing on Windows only | Pre-existing, outside this change (`notification/`, the key step); they pass on CI run 48409858697 | A separate fix for the `write_text()` encoding in `notification/tests/test_event_contract.py` |
| Alerts sent through a team member's personal DEI account | DEI blocks Gmail from the VM; the team asked the DEI helpdesk on 2026-12-09 for a dedicated account or relay | Done on 2026-12-11: DEI allows relaying from its internal network, so user and password are empty (8.3) and no personal account is used |
| Grafana reachable on the VM | Network access unknown | Done on 2026-12-11: Grafana's login page opens over the DEI VPN at the VM's address on port 3000, so no SSH tunnel is needed |

### Requirements delivered

NFR-OBS-01 (central logs), NFR-OBS-02 (broker metrics and dashboard), NFR-OBS-04 (deploy waits for broker
health), NFR-OBS-05 (alerts), NFR-AVL-04 (automatic recovery after restart, verified live), NFR-DEP-06,
NFR-DAT-01 (7-day retention of metrics and logs), NFR-COM-06 (replay safe under duplicates).
