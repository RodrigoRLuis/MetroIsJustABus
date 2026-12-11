# Review: verify-broker-failure-recovery

## 1.1 The branch has PR #177

- **Claim:** `test/verify-broker-failure-recovery` is on `main` with PR #177 (`secure-broker-access`): the internal
  `broker` network and one `RABBITMQ_URL` user per client.
- **Command:** `git log --oneline origin/main | grep -m1 "#177"`; `git rev-list --left-right --count origin/main...HEAD`;
  `docker compose --env-file .env.example config --format json`, reading the `broker` network and each client's
  `RABBITMQ_URL` user.
- **Exit code:** 0. `feeec2e feat(infra): give each broker client its own least-privilege user (#177)`; `0 0` (the
  branch equals `origin/main`, fast-forwarded, no rebase needed); `broker` internal `True` with `inhibit_ipv4`;
  users `core`, `ticketing`, `notification`.
- **Verdict:** PASS. The plan was updated the same day for PR #184 (shared `infra/demo/client.py`, web proxy base
  URL); the status-code question is open in design.md.

## 1.2 Facts the tests rely on (local disposable stack)

- **Stack:** my own Compose project `sba-local`, recreated with `down -v` and `up -d --build --wait` from this
  branch (`ee1ca13`), images tagged `sysrec` so no other local stack's images change, ports moved to `127.0.0.1:18xxx`
  by a scratch override. Staff account created with `python -m core.accounts.bootstrap_staff` and a generated password
  kept outside the repository.
- **Command:** a scratch probe through the proxy (`http://127.0.0.1:18080`) with `infra/demo/client.py`: three stops,
  a line (travel 0, 10, 20 min), a schedule for every day from today for a week with departures 21:45 (5 min before
  now), 21:52 (about 2 min after now) and 22:50 (capacity 50), then publication; occupancy, capacity override,
  disruption with `notification-worker` stopped, purchase and validation.
- **Exit code:** 0. Output (now was 2026-12-10T21:50:46Z, Lisbon is UTC+0 in December):
  ```
  departures ['21:45', '21:52', '22:50']
  FACT running trip: trips generated today (first stop scheduled_at, status):
     2026-12-10T21:52:00Z scheduled 50
     2026-12-10T22:50:00Z scheduled 50
    trip for the departure 5 min ago generated: False
  FACT capacity: occupancy before 50
    override answered capacity 70
    occupancy after 70
  FACT rabbitmqctl: exit 0 line: ['notification.core-events.v1\t1']
    notifications after worker start: [('cancellation', 'core.disruption.registered')]
  FACT validation: near-future trip generated: True
    waiting 42 s for the trip to start
    validation decision accepted
    occupancy 0
  ```
  A second read of the 21:52 trip's occupancy a few seconds later answered `occupancy: 1`.
- **Verdicts:**
  - Running trip from a departure before now: **FAIL.** Core generates no trip whose first stop is at or before
    now, as `publishSchedule` in `contracts/openapi/core-v1.yaml` states; TD-004's assumption is wrong.
  - Past-24:00 departure on the previous service day: **FAIL.** A departure is `00:00`-`23:59`
    (`DepartureTime`); only stop times pass 24:00. A publication also generates trips from today, never for an
    earlier service day.
  - Validation on a trip once it has started: **PASS** (`accepted` on the 21:52 trip after waiting for it).
  - Capacity override reaches ticketing: **PASS** (50, then 70).
  - `rabbitmqctl -q list_queues name messages` without a password: **PASS** (the waiting event shows as `1`).
  - Occupancy counts the boarding: **PASS, but not at once.** The first read right after the validation answered
    0; the projection is asynchronous, so the test must wait for it with a deadline (TD-003).
- **Consequence:** TD-004, its risk, and tasks 2.2 and 4.2 were updated the same day, as the team asked, following
  the project's documentation (seed-demo-data TD-004: departures 00:00-23:59, trips past midnight through travel
  time; seed-demo-data and add-web-end-to-end-tests: no seeding through the databases). The tests seed the next
  departure at least 2 minutes ahead and wait for it to start; occupancy is awaited with a deadline.
  `openspec validate verify-broker-failure-recovery --strict`: exit 0, "Change 'verify-broker-failure-recovery' is
  valid".
- **Task verdict:** PASS. Every fact was checked on a stack, and each one that differed is now reflected in the
  design.
- **Observation, outside this change:** on a fresh broker volume, the first boot failed with
  `Error when reading /var/lib/rabbitmq/.erlang.cookie: eacces`; the volume's cookie was owned by root at the time
  (the healthcheck's `rabbitmqctl` runs as root and can create it before the broker does). The restart policy
  recovered the broker, but the first `up -d --wait` failed. Not seen in CI so far.
- **Addendum to 1.1:** the status-code question named there was decided the same day (option A, TD-001).

## 2.1 Test support: guard, Compose wrapper, waiting, client status

- **Claim:** the `system` marker exists; `testsupport/system.py` skips without `SYSTEM_TEST_COMPOSE`, fails (naming
  the variable, never a value) without `SYSTEM_TEST_DISPOSABLE_STACK=yes`, with a base URL off `localhost` or
  `127.0.0.1`, or without the staff variables; the Compose wrapper waits for healthy services and reads queue depths
  inside the broker container; `wait_until` polls through errors and reports the last value or error at its deadline;
  `ApiClient.request(..., with_status=True)` returns `(status, body)` and the default is unchanged.
- **Command:** `python -m pytest tests/test_system_support.py tests/test_demo_seed.py -q`;
  `python -m ruff check tests testsupport infra`; `git diff --quiet -- tests/test_demo_seed.py`.
- **Exit code:** 0, 0, 0. `62 passed` (the 16 new cases, including `test_nfr_tst_06_system_tests_skip_without_stack`,
  `test_nfr_tst_06_system_tests_refuse_non_disposable_stack`, `test_nfr_tst_06_wait_until_reports_last_value_on_deadline`
  with an injected clock and `test_nfr_tst_06_api_client_returns_status_on_request` with a stub opener, and the
  existing `infra/demo` tests); `All checks passed!`; the demo tests are unchanged.
- **Verdict:** PASS.

## 5.1 The development deployment runs the failure and recovery tests

- **Claim:** `container-build-and-deploy-check` has `Set up Python for system tests` and `Run broker failure and
  recovery tests` after `Check broker isolation and permissions` and before the failure logs and teardown, with the
  TD-002 variables, the end-to-end staff account and no `if`, so a failing test fails the run; `Show service logs on
  failure` also shows `core-worker`, `rabbitmq`, `ticketing` and `notification-worker`; `deploy-production` sets no
  `SYSTEM_TEST_` variable and never runs `tests/system`.
- **Command:** `python -m pytest tests/test_deployment_config.py -q -k "nfr_tst_06 or broker_access"`; then
  `python -m pytest tests/test_deployment_config.py tests/test_deploy_checks.py tests/test_broker_topology.py -q`;
  `python -m ruff check tests/test_deployment_config.py`.
- **Exit code:** 0 (`3 passed`), 1 (`1 failed, 43 passed`), 0. The one failure is
  `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, which fails on this Windows machine before and
  after this change (its bash step cannot run here; noted during #177 and offered as its own session); it passes in CI.
- **Verdict:** PASS for the workflow tests. The step's run on a real runner is task 5.3.

## System test runs on a local disposable stack (2.2, 3.1-3.4, 4.1-4.3)

- **Stack and command:** my Compose project `sba-local` (task 1.2), on `ee1ca13` plus this change's files, with
  `GIT_COMMIT=sysrec`, `SYSTEM_TEST_DISPOSABLE_STACK=yes`, `SYSTEM_TEST_BASE_URL=http://127.0.0.1:18080`,
  `SYSTEM_TEST_COMPOSE="docker compose -p sba-local --env-file .env -f docker-compose.yml -f <scratch ports override>"`
  and a staff account made with `core.accounts.bootstrap_staff`; `python -m pytest tests/system -m system -v`.
- **First runs (2026-12-10):** the five recovery and consultation tests passed; the purchase and access tests passed
  but their teardown failed: `docker compose up -d --no-deps --wait ...` exited 1 with `container
  sba-local-notification-worker-1 is unhealthy`. By hand, with `rabbitmq` stopped, `notification-worker` exits and is
  restarted in a loop and `core-worker` turns unhealthy; `ticketing` stays healthy; after `start rabbitmq` all were
  healthy again within about 30 s, with no restart by hand. `--wait` fails at the first unhealthy state instead of
  waiting. Proposed to the team; they chose to keep `--wait` and repeat it within the 180 s deadline (TD-003 and
  TD-006 updated; `test_nfr_tst_06_compose_up_repeats_while_a_container_is_briefly_unhealthy`,
  `test_nfr_tst_06_compose_up_gives_up_at_the_deadline_with_compose_error`,
  `test_nfr_tst_06_failed_compose_command_reports_its_output`).
- **Final run (2026-12-11), exit code 0:**
  ```
  test_nfr_rel_02_event_waits_in_queue_through_broker_restart PASSED
  test_nfr_avl_04_notification_consumer_catches_up_after_downtime PASSED
  test_nfr_avl_04_ticketing_catches_up_after_downtime PASSED
  test_nfr_rel_02_change_made_while_broker_down_is_delivered PASSED
  test_nfr_avl_02_consultation_while_broker_down PASSED
  test_nfr_avl_02_purchase_and_validation_while_broker_down PASSED
  test_nfr_avl_02_access_rules_apply_while_broker_down PASSED
  7 passed in 462.26s (0:07:42)
  ```
  The session fixture found every event-path service running and healthy before the first test and after the last
  (no setup or teardown error), and the stack was healthy afterwards (`docker compose ps`: 0 unhealthy).
- **Mutation (3.1):** with `rabbitmqctl purge_queue notification.core-events.v1` inserted after the queue check and
  before the broker restart, `-k broker_restart` failed (exit 1): `WaitTimeout: a notification of disruption
  9f462aa6-... not reached within 60 s; last observed: 0`. The line was removed afterwards
  (`grep -c MUTATION` = 0), `ruff check` passed and the support and demo tests passed (`70 passed`).
- **2.2 unit evidence:** `test_nfr_dat_03_departures_roll_over_to_next_service_day` (winter 23:58:30 → `00:01` on
  the next service day; summer 22:57 UTC → `23:59` today and `00:59` the next day, both inside the window),
  `test_nfr_dat_03_next_departure_is_a_whole_minute_at_least_two_minutes_ahead`,
  `test_nfr_tst_06_stopped_or_starting_services_are_reported`: part of `70 passed` above.
- **Verdicts:** 2.2 PASS; 3.1 PASS (with the mutation); 3.2 PASS; 3.3 PASS; 3.4 PASS (the relay and the worker
  recovered without any container restarted by hand: the test only starts `rabbitmq` and waits); 4.1 PASS; 4.2 PASS
  (the test waited for the next departure, then `201`, `200 accepted`, occupancy 1 within 60 s); 4.3 PASS.
- **Not verified here:** the same run on a GitHub runner (task 5.3).
