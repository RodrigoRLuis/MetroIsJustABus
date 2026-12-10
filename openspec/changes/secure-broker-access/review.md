# Review: secure-broker-access

Evidence for each task, recorded while applying the change on branch `feat/secure-broker-access`
(Windows 11 host, Docker 29.9.1, Compose v5.6.0, Python 3.13.3). Each entry: Claim, Command, Exit code, Verdict.

## 1.1 ADR-016

- **Claim:** `docs/adr/016-broker-access-control.md` exists, cites NFR-SEC-02, NFR-SEC-05, NFR-DEP-02 and NFR-DEP-05,
  is linked from design.md TD-001, and ADR-008 names it under "Extended by".
- **Command:** `for id in NFR-SEC-02 NFR-SEC-05 NFR-DEP-02 NFR-DEP-05; do grep -q "$id" docs/adr/016-broker-access-control.md && echo "$id ok"; done; grep -c "016-broker-access-control.md" openspec/changes/secure-broker-access/design.md; grep -n "Extended by: ADR-016" docs/adr/008-deployment-secrets.md`
- **Exit code:** 0 (four `ok` lines, 1 link, line 6 of ADR-008)
- **Verdict:** PASS

## 2.3 RabbitMQ behaviour that TD-002 relies on

Throwaway broker: `docker run -d --rm --name sba-probe -e RABBITMQ_DEFAULT_USER=admin -e RABBITMQ_DEFAULT_PASS=... -p 127.0.0.1:25672:5672 -p 127.0.0.1:25673:15672 rabbitmq:4-management-alpine` (the image of `docker-compose.yml`).

- **Claim:** importing `permissions` for a user that does not exist is rejected, so users must be created first.
- **Command:** `POST /api/definitions` with `{"permissions":[{"user":"ghost",...}]}`
- **Exit code:** HTTP 400 `{"error":"bad_request","reason":"{no_such_user,<<\"ghost\">>}"}`; `GET /api/users/ghost` 404 (nothing half-created)
- **Verdict:** PASS (confirms the ordering of TD-002: `PUT /api/users` first, then the definitions)

- **Claim:** once the user exists, importing its permissions succeeds and is idempotent.
- **Command:** `PUT /api/users/core` (HTTP 201), then `POST /api/definitions` with the `core` permission entry, twice (Python `urllib`; Git Bash's curl mangled the inline JSON on this Windows host, which does not affect the loader, which runs in the RabbitMQ container)
- **Exit code:** HTTP 204, 204; `GET /api/permissions/%2F/core` 200 with the entry
- **Verdict:** PASS

- **Claim:** `PUT /api/users/<name>` replaces the password, so redeploying rotates it.
- **Command:** `PUT /api/users/core` with a second password (HTTP 204), then AMQP logins with pika 1.3.2
- **Exit code:** old password -> `ProbableAuthenticationError`; new password -> authenticated, then `ProbableAccessDeniedError` (no vhost permission yet, as expected for a bare user). Management `whoami` returns 401 for both, because a user without tags cannot use the management API (supports the "no management API" scenario).
- **Verdict:** PASS. TD-002 needs no change.

## 2.1 Permissions in the definitions

- **Claim:** `definitions.json` grants each client exactly the TD-001 rights; no `configure` for anyone; no users,
  passwords or hashes committed.
- **Command:** `python -m pytest -q tests/test_broker_topology.py` (includes `test_nfr_sec_05_definitions_grant_least_privilege`)
- **Exit code:** 0 (4 passed)
- **Verdict:** PASS

- **Claim:** the test catches a widened right (mutation check).
- **Command:** set `core`'s read to `.*` in a copy of `definitions.json`, run `-k least_privilege`, restore the file
- **Exit code:** 1 (`AssertionError: ('core', 'read')`); file restored, `git diff` shows only the 30 added lines
- **Verdict:** PASS

- **Claim (spec correction, agreed with the user on 2026-12-10):** RabbitMQ grants `queue.purge` with the read right.
  The users of TD-001 loaded into a real broker (`rabbitmq:4-management-alpine`, users created with `PUT /api/users`,
  then `definitions.json` posted) give:

  | user | operation | result |
  |---|---|---|
  | notification | purge own queue | allowed |
  | notification | purge `ticketing.core-events.v1` | 403 ACCESS_REFUSED |
  | ticketing | purge own queue | allowed |
  | dlq-replay | purge `notification.core-events.v1.dlq` | allowed |
  | notification | delete own queue | 403 ACCESS_REFUSED |
  | notification | non-passive declare of own queue | 403 ACCESS_REFUSED (TD-004 is required) |
  | notification | passive declare of own queue | allowed |

  The spec scenario "Client cannot change the topology" said every purge is refused. It now refuses purge only on
  queues the client may not read, and explains why purging a queue it reads adds nothing. design.md TD-001 and
  TD-004, ADR-016 and task 2.4 were updated to match.
- **Command:** probe script with pika 1.3.2 against the throwaway broker `sba-probe`
- **Exit code:** 0
- **Verdict:** PASS (after the artifact correction)

## 2.2 Loader provisions the client users

- **Design adjustment (TD-002 mechanism, same behaviour):** the RabbitMQ image has no `curl`, and its BusyBox `wget`
  only sends `GET`/`POST` (`docker exec sba-probe sh -c 'command -v curl; wget --help'`: no curl, no `--method`),
  so the planned `PUT /api/users` cannot run in the `rabbitmq-definitions` container. A real broker accepts users
  with a plain `password` inside the definitions `POST`: importing `{"users":[{"name":"viadefs","password":...,"tags":""}],"permissions":[...]}`
  returned 204, the first password logged in; a re-import with a second password returned 204, after which the first
  password gave `ProbableAuthenticationError` and the second logged in. The loader therefore adds a `users` array to
  the posted document at run time, in a mode-600 temporary file deleted on exit. design.md TD-002, ADR-016 and task
  2.2's wording were updated. Verdict: PASS.

- **Claim:** the loader refuses placeholder, unset, short and URL- or JSON-unsafe passwords before any request,
  naming the variable and never the value; valid values pass validation and are never printed; the loader's user
  list, the test helper's and the definitions' permissions name the same four users.
- **Command:** `python -m pytest -q tests/test_broker_topology.py`
- **Exit code:** 0 (12 passed: 6 rejection cases, the valid case, the user-list match, and the earlier tests)
- **Verdict:** PASS

- **Claim:** in the real `rabbitmq:4-management-alpine` image (BusyBox `sh` and `wget`), the loader creates the four
  client users without tags, keeps the administrator, and a client logs in with its provisioned password.
- **Command:** `docker run --rm --network container:sba-probe --entrypoint sh -v .../load-definitions.sh -v .../definitions.json -e ... rabbitmq:4-management-alpine /usr/local/bin/load-definitions.sh`, then `rabbitmqctl -q list_users` and a pika login as `core`
- **Exit code:** 0; `admin [administrator]`, `core []`, `dlq-replay []`, `notification []`, `ticketing []`; "core login with provisioned password: ok"
- **Verdict:** PASS

## 3.1 Clients connect with their own password; placeholders only in `.env.example`

- **Claim:** `core-worker`, `ticketing` and `notification-worker` each get a `RABBITMQ_URL` built from their own
  password variable with a `:?` message; the loader receives all four; only the broker and loader see the
  administrator password; `.env.example` holds placeholders only and no `RABBITMQ_URL`; Compose has no literal broker
  password.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_broker_topology.py tests/test_deployment_config.py tests/test_notification_deployment.py`; `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
- **Exit code:** pytest 1: 25 passed, 1 failed; ruff 0. The failure is
  `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, which runs the workflow's key step under
  `bash` with `PATH=/usr/bin:/bin`, where this Windows host has no `openssl` (Git Bash keeps it in `/mingw64/bin`).
  `main`'s own copy of the test fails identically here (`git show origin/main:tests/test_deployment_config.py`, run
  with `-k key_step`: 1 failed), so it is pre-existing and environmental; it runs on CI's Ubuntu runner (5.5). The new
  and updated tests (`test_nfr_sec_02_each_client_url_uses_its_own_password`,
  `test_nfr_sec_02_no_broker_password_committed`, `test_nfr_dep_03_declarative_topology_configuration`,
  `test_nfr_avl_04_core_worker_service_configured`) pass.
- **Verdict:** PASS for this task's claims

- **Claim:** Compose refuses to start without a client password and names the variable.
- **Command:** `docker compose --env-file .env.example config -q` (exit 0), then the same with the
  `RABBITMQ_TICKETING_PASSWORD` line removed
- **Exit code:** 1: `required variable RABBITMQ_TICKETING_PASSWORD is missing a value: set RABBITMQ_TICKETING_PASSWORD in the env file`, for both `rabbitmq-definitions` and `ticketing`
- **Verdict:** PASS

## 3.2 Notification checks its queue passively

- **Claim:** `notification-worker` only checks that its queue exists (`queue_declare(passive=True)`), so its user
  needs no `configure` right; review.md 2.1 shows the non-passive declare is refused with 403 for that user.
- **Command:** `python -m pytest -q -p no:cacheprovider notification/tests/test_worker.py` (includes
  `test_nfr_sec_05_worker_checks_queue_passively`; `test_fr_not_05_event_acknowledged_only_after_commit` updated)
- **Exit code:** 0 (29 passed)
- **Verdict:** PASS for the unit level. The worker's integration tests run in the full integration run (3.5).

## 3.3 A refused login is an outage in every client

- **Claim:** a `ProbableAuthenticationError` (wrong password, or user not provisioned yet), whose message carries
  the URL and password, is retried like an unreachable broker and logged without either: core's relay retries on
  its backoff and publishes once accepted; ticketing's consumer retries after 1 and 2 s and starts its session;
  notification's worker retries after 1, 2, 4 and 8 s and exits 1 for its restart policy. No client code needed
  a change: each already catches `AMQPError`/`AMQPConnectionError`, of which pika's refusal is a subclass.
- **Command:** `python -m pytest -q -p no:cacheprovider core/tests/test_relay.py core/tests/test_worker.py ticketing/tests/test_trip_event_worker.py notification/tests/test_worker.py`
- **Exit code:** 0 (63 passed, including the three `*_auth_refusal` tests)
- **Verdict:** PASS

## 4.1 The broker on an internal network

- **Claim:** the `broker` network is `internal`; `rabbitmq` and `rabbitmq-definitions` are on it alone; exactly
  `core-worker`, `ticketing`, `notification-worker`, `dlq-replay` and `prometheus` also join it; web, the core and
  notification APIs, Grafana and the databases stay on `app`; the integration override lifts `internal`.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_broker_topology.py` (includes
  `test_nfr_sec_05_broker_only_on_internal_network`); `docker compose --env-file .env.example --profile tools config --format json` and the same with `-f docker-compose.yml -f docker-compose.integration.yml`
- **Exit code:** 0 (15 passed). Resolved config: `broker network: True`; with the override, `internal` unset and
  `rabbitmq` ports `127.0.0.1:5673->5672`, `127.0.0.1:15673->15672`.
- **Verdict:** PASS

## Local stack used for 3.4, 4.2 and 5.2

A full stack of this branch as its own Compose project, next to the user's running stacks (`obs-local`, which holds
host ports 8000-8002, 8080 and 3300, and `broker-obs-sample`, which holds 5673 and 15673; neither was touched):
`docker compose --env-file .env -p sba-local -f docker-compose.yml -f <scratchpad>/ports.override.yml up -d --build --wait`,
where the override only moves the published host ports to 18000-18002, 18080 and 13000 (`ports: !override`). `.env`
was created by `python infra/dev_keys.py .env` (3.5). The first `up` exited 1 because RabbitMQ needed 28.5 s to boot
on a host also running the full integration suite, longer than its healthcheck allows; the broker turned healthy on
its own and a second `up --wait` exited 0 with every service healthy and `rabbitmq-definitions` logging "RabbitMQ
definitions and broker users loaded". No change was made for this: the healthcheck predates this change and CI's
runner is not shared.

## 3.4 `dlq-replay` runs as its own user

- **Claim:** the `dlq-replay` service is in the `tools` profile (not started by `up`; `config --services` omits it),
  connects as `dlq-replay`, and lists and replays a dead-lettered event.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_dlq_replay.py`; on `sba-local`, with
  `notification-worker` stopped, one message published to `notification.core-events.v1.dlq` as the administrator
  (`{"routed":true}`), then `docker compose ... run --rm -T dlq-replay --consumer notification` and the same with
  `--replay`, then `rabbitmqctl -q list_queues name messages`
- **Exit code:** pytest 0 (16 passed); list 0, printing `{"event_id":"0f4b8e9e-...0001","event_type":"core.trip.cancelled","correlation_id":"sba-check","retry_count":0,"dead_letter_reason":""}`;
  replay 0; queues afterwards `notification.core-events.v1.dlq 0`, `notification.core-events.v1 1`. The test message
  was purged before `notification-worker` was started again.
- **Verdict:** PASS

## 4.2 The network behaves as designed

- **Claim:** this stack's broker publishes no host port; `core`, `notification`, `web` and `grafana` cannot resolve
  `rabbitmq` (while they resolve `prometheus`, so the lookup itself works); Prometheus still scrapes the broker;
  a stray `ports:` line on the internal-only broker publishes nothing; with `internal: false` (as in the integration
  override) a published port is reachable.
- **Command:** `docker port sba-local-rabbitmq-1` (0 lines); `bash infra/deploy/check-broker-access.sh docker compose --env-file .env -p sba-local -f docker-compose.yml -f <override>`;
  `docker compose ... exec -T web|grafana sh -c 'getent hosts rabbitmq || nslookup rabbitmq 127.0.0.11'` and the same
  for `prometheus`; an override adding `ports: ["127.0.0.1:15672:15672"]` to `rabbitmq` only, then
  `docker inspect` (binding configured), a TCP connect and `curl http://127.0.0.1:15672/api/overview`
- **Exit code:** check script: 6 PASS lines and `FAIL: the broker port 5672 is reachable from the host`, exit 1. The
  listener on 5672 is another of the user's containers, `openspec-rabbitmq-test` (`0.0.0.0:5672->5672`), found with
  `Get-NetTCPConnection -LocalPort 5672` and `docker ps`; this stack's broker has no mapping. web and grafana: cannot
  resolve `rabbitmq`, resolve `prometheus`. Stray port: binding `127.0.0.1:15672` configured, `docker port` empty,
  connection refused, curl `HTTP 000`. With `internal: false` (5.2 below) 15672 was reachable.
- **Verdict:** PASS. The integration override's own ports (5673, 15673) were not brought up here because the user's
  `broker-obs-sample` holds them; its resolved configuration was checked in 4.1.

## 5.2 `check-broker-access.sh`

- **Claim:** the script passes on a correctly isolated stack (apart from the host's unrelated 5672 listener above)
  and fails, naming each break, when isolation is broken.
- **Command:** on `sba-local` with an extra override that publishes `127.0.0.1:15672`, sets `broker.internal: false`
  and puts `core` on `[app, broker]` (`down`, then `up -d --wait`: exit 0), run the script; then `down` and `up`
  without that override and run it again. `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k checks_broker_access`
- **Exit code:** broken stack: exit 1 with `FAIL: the broker port 15672 is reachable from the host` and
  `FAIL: core, outside the broker network, resolves the broker` (and the unrelated 5672); restored stack: only the
  unrelated 5672 failure. pytest 0 (1 passed).
- **Verdict:** PASS

## 3.6 Documentation commands run as written

- **Claim:** the commands in the changed sections of `docs/broker-operations.md`, `docs/broker-topology.md` and
  `README.md` work on a local stack (`dc` = `docker compose --env-file .env -p sba-local -f docker-compose.yml -f <ports override>`).
- **Command:** `dc exec rabbitmq rabbitmqctl -q list_permissions -p /`; `dc exec rabbitmq rabbitmqctl -q list_connections user`;
  rotate `RABBITMQ_CORE_PASSWORD` in `.env` with `openssl rand -hex 16`, then `dc up -d --wait`, then connect from
  `core-worker` with the old password and with the worker's `RABBITMQ_URL`; `dc run --rm dlq-replay --consumer notification`
  and the same with `--replay`; `dc exec rabbitmq rabbitmqctl delete_user stale-test` (on a throwaway user added first);
  `dc exec rabbitmq rabbitmqctl change_password metro <new>`, then the new value in `.env` and `dc up -d --wait`;
  `python infra/dev_keys.py .env` (the `make dev-keys` recipe; no `make` on this host).
- **Exit code:** all 0. `list_permissions` shows the five users with exactly the TD-001 patterns (`metro` `.*`);
  `list_connections user` shows `core`, `notification`, `ticketing` (one each) and no client as `metro`. After the
  rotation: `old core password: refused`, `new core password (worker URL): accepted`, `core-worker` healthy and
  recreated. List: exit 0 with an empty DLQ; replay: `replayed 0 event(s) from notification.core-events.v1.dlq`.
  `delete_user`: the user is gone from `list_users`. After the admin change `rabbitmq-definitions` exited 0, so it
  authenticated with the new password. `dev_keys.py` filled the placeholders (see 3.5).
- **Verdict:** PASS

## 5.1 Development deployment generates broker passwords

- **Claim:** the development job's secret step generates `RABBITMQ_PASSWORD` and the four client passwords with
  `openssl rand -hex 16`, masks each with `::add-mask::` and writes it to `$GITHUB_ENV`, without printing a value.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k dev_deploy_generates_broker_passwords`
  (the test extracts the step and runs it with Git Bash, `shutil.which("bash")`, against a temporary `GITHUB_ENV`)
- **Exit code:** 0 (passed)
- **Verdict:** PASS. The step's run in a real workflow is covered by 5.5.

## 5.3 A failed `docker compose up` in production rolls back

- **Claim:** in `deploy-production`, a non-zero `docker compose up` (such as a missing broker password) takes the
  rollback branch, as a failed probe already did.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k "failed_compose_up_rolls_back or removes_renamed_services"`.
  Mutation check, earlier: with the old `docker compose ... up`/`if probe` form restored, the new test failed.
- **Exit code:** 0 (2 passed); mutation: 1 (the new test failed, as expected)
- **Verdict:** PASS
- **Addendum:** the full suite then showed that `test_nfr_dep_06_production_probe_checks_broker_and_workers`
  located the first probe by the literal `if probe "$commit"`, which this task replaces by design. Its anchor
  is now `probe "$commit"; then`; both assertions (the checker is copied before the first probe; the healthy
  branch reports observability) are unchanged. `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py`:
  12 passed, 1 failed: `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, which runs a bare
  `bash` that resolves to WSL's launcher on this Windows host and fails the same way on `main`; it is outside
  this change and passes on the Linux CI runner.

## 4.3 Network documentation matches Compose

- **Claim:** `docs/broker-topology.md` and ADR-014 describe the network as `docker-compose.yml` defines it.
- **Command:** a Python `yaml.safe_load` of `docker-compose.yml` listing the services on `broker`, the network's
  `internal` flag, Prometheus's networks and the broker's `ports`, compared with the network paragraph of
  `docs/broker-topology.md` and ADR-014's communication table (now noting Prometheus on both networks, with
  "Extended by: ADR-016" in its header)
- **Exit code:** 0. On `broker`: `core-worker`, `dlq-replay`, `notification-worker`, `prometheus`, `rabbitmq`,
  `rabbitmq-definitions`, `ticketing` (the same set the document names); `internal: True`; Prometheus on
  `['app', 'broker']`; broker `ports: None`.
- **Verdict:** PASS

## 5.4 Development and production use separate broker credentials

- **Claim:** the development job runs every Compose command on `.env.example`, generates its broker passwords
  before the first one and ends with `down -v` (always); `deploy-production` runs every Compose command on
  `--env-file .env` and never mentions `.env.example`. ADR-006 decision 7 and ADR-008's production list name the
  broker passwords.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k separate_broker_credentials`;
  mutation: one `deploy-production` call changed to `--env-file .env.example` on a backed-up workflow, test rerun,
  workflow restored (`cmp` identical)
- **Exit code:** 0 (1 passed); mutation: 1 (`assert {'.env', '.env.example'} == {'.env'}`)
- **Verdict:** PASS

## 2.5 Users and permissions survive a broker restart

- **Claim:** after a broker restart with its volume kept, and without the definitions step running again, the
  client users and their permissions are unchanged and the clients reconnect as themselves.
- **Command (manual, on `sba-local`):** `dc restart rabbitmq`, then `dc exec rabbitmq rabbitmqctl -q list_permissions -p /`
  compared with `definitions.json`, and `rabbitmqctl -q list_connections user`; the times of the last
  `rabbitmq-definitions` run and of the restart from `docker inspect`
- **Exit code:** 0. The definitions step last ran at 15:08:00 and the broker restarted at 15:09:28 (healthy after
  35 s); the live permissions equal the TD-001 patterns; `core`, `notification` and `ticketing` reconnected as
  their own users.
- **Verdict:** PASS for the behaviour.
- **Command (task's own check):** `test_nfr_sec_05_users_survive_broker_restart`, run with `RABBITMQ_TEST_COMPOSE_PROJECT`
  as `docs/broker-topology.md` describes. The test is written and collected; its guard requires the integration
  override's ports `127.0.0.1:5673` and `15673`.
- **Verdict:** DEFERRED. Those ports are held by another of the user's stacks (`broker-obs-sample`), which this
  work does not stop. Follow-up: run the documented procedure once the ports are free, and append the output here.

## Integration run (2.4, 3.2, 3.5)

- **Command:** the steps of `make test-integration` (throwaway PostgreSQL and RabbitMQ, the loader with four
  `secrets.token_hex(16)` client passwords, then pytest; scripted because this host has no `make`), restricted to
  the files that touch the broker: `core/tests/integration/test_broker_access.py`, `test_event_routing.py`,
  `test_outbox_relay.py`, `test_event_publishing_acceptance.py`, `notification/tests/integration/test_event_worker.py`,
  `tests/integration/test_dlq_replay.py`, `test_core_to_notification_events.py`, `test_core_to_notification_delivery.py`,
  `ticketing/tests/integration/test_core_trip_contract.py`
- **Exit code:** 0. The loader printed `RabbitMQ definitions and broker users loaded from infra/rabbitmq/definitions.json`;
  75 passed, 2 skipped (the opt-in restart tests, see 2.5), in 6 min 34 s.
- A full local run of all ~470 integration tests was started and stopped after 50 minutes, during the pre-existing
  consultation performance seed, which does not touch the broker; the full suite runs in the backend CI job (5.5).

### 2.4 Broker access tests

- **Claim:** the six tests of `test_broker_access.py` (15 cases) pass against a broker provisioned by the loader.
- **Verdict:** PASS locally (run above). The backend CI job part of the check is covered by 5.5.

### 3.2 Notification worker checks its queue passively

- **Claim:** the worker uses `queue_declare(queue, passive=True)` and its integration tests still pass.
- **Command:** `python -m pytest -q -p no:cacheprovider notification/tests/test_worker.py -k passively` (0, 1 passed)
  and `notification/tests/integration/test_event_worker.py` in the run above.
- **Verdict:** PASS

### 3.5 Throwaway broker passwords for local, test and CI brokers

- **Claim:** `infra/dev_keys.py` fills only missing or placeholder broker passwords; the Makefile and the CI
  loader step pass throwaway client passwords; the integration run is green with them.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_dev_keys.py tests/test_broker_topology.py -k "dev_keys or ci_broker_loads"`
  (0, 7 passed); the Makefile's loader invocation, scripted, in the run above (0).
- **Verdict:** PASS for the restricted run. The full `make test-integration` suite is DEFERRED to the backend CI job
  of 5.5: locally it would take over an hour on this host, almost all in tests that do not touch the broker.

## 4.4 The broker keeps its node name (review of PR #177, finding P1)

- **Claim:** the broker's data is stored under `rabbit@<hostname>`; without a fixed hostname the recreation caused by
  the network change starts an empty broker that passes every healthcheck. With `RABBITMQ_HOSTNAME` set to the old
  container hostname the data is kept, and the default `rabbitmq` keeps data across later recreations.
- **Command:** a worktree of `43a65d0` (`main` before this change) started `rabbitmq` and `rabbitmq-definitions` as
  project `p1-mig` with its `.env.example`; a persistent message was published to `notification.core-events.v1.dlq`
  through the management API inside the container; then this branch's Compose file, same project and volume:
  (a) without `hostname`; (b) with `hostname: ${RABBITMQ_HOSTNAME:-rabbitmq}` and `RABBITMQ_HOSTNAME=<old hostname>`,
  then `--force-recreate`; (c) a fresh project `p1-new` with the default, a message queued, `--force-recreate`.
  `rabbitmqctl -q list_queues name messages`, `list_users`, `ls /var/lib/rabbitmq/mnesia`.
  `python -m pytest -q -p no:cacheprovider tests/test_broker_topology.py -k fixed_node_name`
- **Exit code:** all 0. Old hostname `95fb25aa8e38`, DLQ 1 message. (a) hostname `2c93f83dd4f2`, definitions exit 0,
  broker healthy, DLQ **0** messages, and both `rabbit@2c93f83dd4f2` and `rabbit@95fb25aa8e38` in `mnesia`: the defect
  reproduced. (b) hostname `95fb25aa8e38`, DLQ 1 message, users `core dlq-replay metro notification ticketing`; after a
  forced recreation still 1. (c) hostname `rabbitmq`, 1 message before and after a forced recreation, one node
  directory. pytest: 1 passed. The probe stacks, volumes and worktree were removed.
- **Verdict:** PASS. Production needs `RABBITMQ_HOSTNAME` in the VM's `.env` before the merge (Migration Plan step 1).

## 5.6 The isolation check fails when it cannot run (review of PR #177, finding P2)

- **Claim:** check 2 of `check-broker-access.sh` passes only on a failed name lookup (exit status 3); a resolved name
  or any other failure (stopped container, exec or Python failing) is a FAIL that says so.
- **Command:** `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k isolation_check` (a stub
  Compose command returning each exit status); mutation: the previous script restored from `HEAD`, test rerun, script
  restored.
- **Exit code:** 0 (4 passed); mutation: 1 (2 failed: statuses 1 and 137 passed as isolation).
- **Verdict:** PASS

## 6.1 Production variables (in progress)

- **Claim:** the VM's `.env` holds the four client passwords before the merge.
- **Evidence:** PR #177 comment by the VM administrator (RodrigoRLuis, 2026-12-10T15:59:54Z): the four variables are
  set, each 32 hex characters from `openssl rand -hex 16`, `RABBITMQ_PASSWORD` unchanged, the previous `.env` backed
  up; no value quoted.
- **Verdict:** PASS for the passwords. Still open: `RABBITMQ_HOSTNAME` (4.4) before the merge, and the post-merge
  `list_permissions` / `list_connections user` check on the VM.
- **Addendum (CI run 48606314342, commit 2208434):** the hardened check failed in CI with `FAIL: notification: the
  name lookup did not run (exit status 1)`. Cause, from the job log: the earlier step `Probe backend health and
  version endpoints` stops `notification` to test graceful degradation (added in #70) and never starts it again, so
  the previous check had been passing on a stopped container, the false pass of finding P2. That step now ends with
  `docker compose --env-file .env.example up -d --wait notification`, and
  `test_nfr_sec_05_dev_deploy_checks_broker_access` asserts that any earlier step that stops `notification` starts
  it again (fails with the line removed: mutation). Local repro on `sba-local`: with `notification` stopped the
  script prints the same FAIL; after `up -d --wait notification`, both name checks, the permission check and the
  Prometheus check pass (5672 is the user's unrelated `openspec-rabbitmq-test`). pytest on the two config files:
  32 passed, 1 failed (the pre-existing Windows-only key-step test).

## 4.5 Second review of PR #177: rollback keeps the node name; host cannot reach the container IP

- **Claim (rollback):** a rollback to a commit whose Compose file sets no broker hostname keeps the node name and the
  queued events, through an override the deploy adds; a production deploy without `RABBITMQ_HOSTNAME` changes nothing.
- **Command:** this branch's Compose file, project `rb-test`, `RABBITMQ_HOSTNAME=prodnode4f2a`, a persistent message
  published to `notification.core-events.v1.dlq`; then a worktree of `43a65d0` (`main` before this change),
  `docker compose --env-file .env -p rb-test -f docker-compose.yml -f broker-hostname.override.yml up -d --wait
  --remove-orphans rabbitmq rabbitmq-definitions` (the override the workflow writes); control: the same without the
  override. `python -m pytest -q -p no:cacheprovider tests/test_deployment_config.py -k "rolls_back or needs_broker_hostname or removes_renamed or production_probe or separate_broker"`
- **Exit code:** all 0. With the override: hostname `prodnode4f2a`, network `rb-test_app`, DLQ 1 message. Without:
  hostname `e9dfb7371890`, queue absent. pytest: 5 passed. The stacks and worktree were removed.
- **Verdict:** PASS

- **Claim (host isolation):** with `internal: true` only, the Docker host reaches the broker's container IP; with
  `inhibit_ipv4` it does not, the clients and the Prometheus scrape still work, and `check-broker-access.sh` checks it.
  The integration override still publishes its ports.
- **Command:** `docker run --network host busybox nc -z -w 3 <broker ip> <port>` on `sba-local` (old network);
  a throwaway internal network with `-o com.docker.network.bridge.inhibit_ipv4=true` (container-to-container by
  name, host to container); the check script run from the Docker host's network
  (`docker run --network host -v /var/run/docker.sock ... docker:cli bash infra/deploy/check-broker-access.sh docker compose ... -p sba-local ...`)
  before and after recreating `sba-local` with the new network (`down` keeping volumes, `up -d --wait`); the
  integration override with an alternative management port (`127.0.0.1:25673`), `GET /`;
  `python -m pytest -q -p no:cacheprovider tests/test_broker_topology.py -k internal_network`
- **Exit code:** old network: 5672, 15672 and 15692 reachable on `172.26.0.2`; the script printed three
  `FAIL: the broker port ... is reachable from the host at its container address 172.26.0.2` (exit 1). Throwaway
  network: container-to-container OK, host not reachable. New network (`inhibit_ipv4:true`, no gateway): the three
  container-address checks PASS, both name checks, the permission check and the Prometheus check PASS, every client
  healthy; the only FAIL is `127.0.0.1:5672`, the user's unrelated `openspec-rabbitmq-test`. Integration override:
  `internal=false`, `inhibit_ipv4:false`, management `200`. pytest: 1 passed.
- **Verdict:** PASS. Engine 29.9.1 (Docker Desktop); the CI run (5.5) repeats the check on the Linux runner.
