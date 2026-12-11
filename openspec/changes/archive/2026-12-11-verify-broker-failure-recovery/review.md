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

## 5.2 `make test-system` and its documentation

- **Claim:** `make test-system` starts the throwaway project `metro-system`, creates its own staff account, runs the
  system tests and removes the stack with its volumes; `docs/broker-topology.md` ("Run failure and recovery tests") and
  the README's test levels document it; `make test` reports the system tests as skipped.
- **Command:** this machine has no `make`, so the target's recipe was run in bash with make's expansion done by hand
  (`$$` → `$`) and only the overridable variables changed to free ports, because the documented ports belong to
  another local stack: `SYSTEM_COMPOSE='docker compose --env-file .env -p metro-system -f docker-compose.yml -f <ports
  28xxx override>'`, `SYSTEM_BASE_URL=http://127.0.0.1:28080`, `GIT_COMMIT=sysrec`. For `make test`'s selection:
  `python -m pytest -m "not integration" tests/system -q -rs` without `SYSTEM_TEST_COMPOSE`.
- **Runs:**
  - First run (recipe without a retry): exit 1, `dependency failed to start: container metro-system-rabbitmq-1 is
    unhealthy`. The broker's first boot on a fresh volume hit the Erlang cookie problem (task 1.2); a fresh broker alone
    started cleanly 3/3. The team chose a retry in the target (TD-008).
  - Second run (one retry): the retry failed on `core-worker`, unhealthy until it reconnects; the target now allows
    three attempts (TD-008 updated, commit `47bf34f`). A third run broke on my own scratch copy of the recipe (a literal
    `\n`), not on the target.
  - Final run, exit 0: attempt 1 failed on `rabbitmq` and attempt 2 on `notification-worker`, attempt 3 succeeded;
    `Staff account created.`; `7 passed in 599.78s (0:09:59)`; afterwards `docker compose ls -a` has no `metro-system`
    and no `metro-system` volume is left.
  - `make test`'s selection: `7 skipped`, each "SYSTEM_TEST_COMPOSE is not set; the system tests run only against a
    disposable stack (`make test-system`)".
- **Verdict:** PASS for the recipe, the documentation and the skip. Running the target through `make` itself was
  first DEFERRED (no `make` on this machine); it was then run through `make` itself, see 5.4, and passed.

## 5.3 The development deployment runs the tests on a GitHub runner

- **Claim:** on PR #186, `Container Build & Development Deployment` runs the system tests on its stack and the run is
  green.
- **Command:** `gh run view 48685563933 --json jobs`; `gh run view --job 149659286315 --log`, searched for the test
  results.
- **Run:** https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48685563933, on `e868436` (this branch with
  `main` merged in by "Update branch", including #168's rolling trip window). Earlier runs on `31dae5d` and `47bf34f`
  were cancelled by the next push and by that merge.
- **Exit code:** 0. Every job `success` (`Deploy to Production VM` skipped, as for every pull request). The step's log:
  ```
  test_nfr_rel_02_event_waits_in_queue_through_broker_restart PASSED [ 14%]
  test_nfr_avl_04_notification_consumer_catches_up_after_downtime PASSED [ 28%]
  test_nfr_avl_04_ticketing_catches_up_after_downtime PASSED [ 42%]
  test_nfr_rel_02_change_made_while_broker_down_is_delivered PASSED [ 57%]
  test_nfr_avl_02_consultation_while_broker_down PASSED [ 71%]
  test_nfr_avl_02_purchase_and_validation_while_broker_down PASSED [ 85%]
  test_nfr_avl_02_access_rules_apply_while_broker_down PASSED [100%]
  7 passed in 324.27s (0:05:24)
  ```
  The backend job (`Backend Quality & Tests`) passed with the system tests collected and skipped there.
- **Verdict:** PASS.

## 5.4 The broker healthcheck waits for its cookie; `make test-system` through `make` itself

- **Claim:** the broker's healthcheck runs its CLI tools only once the broker's own `.erlang.cookie` exists and has a
  `start_period` of 60 s (TD-008, revised); `docs/broker-operations.md` no longer says the broker is healthy on its
  second start; `make test-system`, run through `make` itself on a fresh stack, passes.
- **Command:** GNU Make 4.4.1 (installed with `winget install ezwinports.make`), run from Git Bash on the working tree
  of `4e6258c` plus this task's changes: `make test-system SYSTEM_COMPOSE="docker compose --env-file .env -p
  metro-system -f docker-compose.yml -f <ports 28xxx override>" SYSTEM_BASE_URL=http://127.0.0.1:28080`, with only the
  overridable variables changed, because the documented ports belong to another local stack. A second shell recorded
  the broker's state and logs every 5 s while it ran.
- **Before the fix**, through `make`:
  - Run 1: exit 2. All three attempts failed with `container metro-system-rabbitmq-1 is unhealthy`.
  - Run 2: exit 2, the same failure. The broker's log showed `Error when reading /var/lib/rabbitmq/.erlang.cookie:
    eacces` (`crasher: auth:init_no_setcookie/0`), and the container restarted once. The cookie in the volume had group
    `root`. The broker stayed unhealthy across all three attempts, because the attempts reuse the same volume.
- **Test first:** `test_nfr_dep_03_broker_healthcheck_waits_for_its_cookie` failed before the change to
  `docker-compose.yml` and passed after it. `python -m pytest tests/ -m "not integration and not system"`: 594 passed
  and 1 failed. The failure, `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, also fails without
  this change on this machine: the CI step's `openssl` pipeline does not run on Windows. `docker compose config -q`:
  exit 0. `ruff check`: clean.
- **After the fix**, through `make`:
  - Run 3: exit 2. No `eacces` and no restart, but the broker stayed unhealthy. With 34 containers running on this
    machine, the healthcheck command took 10.4 s and 9.6 s, measured on another stack's broker, against a `timeout` of
    10 s. After my own `sba-local` stack was removed (19 containers left), the broker became healthy.
  - Run 4: exit 2. The broker was healthy after 75 s with 0 restarts, but `rabbitmq-definitions` failed. A `git stash`
    I had run had rewritten the working tree's `.sh` files with CRLF line endings (`core.autocrlf`); this is a local
    checkout problem, not the target's. I restored LF line endings.
  - Run 5: **exit 0**. The broker was healthy after 60 s with 0 restarts throughout. Attempt 1 failed on
    `notification-worker`, unhealthy until it connects (TD-003); attempt 2 succeeded. `Staff account created.`; all 7
    system tests passed; `7 passed in 446.57s (0:07:26)`. Afterwards `docker compose ls -a` and `docker volume ls`
    show nothing for `metro-system`.
- **Verdict:** PASS. The cookie fix removes the broker crash on a fresh volume.
- **Observation, no change:** on a heavily loaded machine the healthcheck's two CLI calls can take about as long as
  its 10 s `timeout`, and the broker then stays unhealthy although it runs. With less load it was healthy within 60 to
  75 s. The timeout was not raised, because the only evidence comes from this one overloaded machine.

## 6.1 Summary

| Claim | Evidence | Verdict |
|---|---|---|
| 1.1 Branch has #177 | 1.1 | PASS |
| 1.2 Facts the tests rely on; TD-004 corrected where they differed | 1.2 | PASS |
| 2.1 Guard, Compose wrapper, `wait_until`, `with_status` | 2.1 | PASS |
| 2.2 Seeding, departures across midnight, healthy-stack fixture | System test runs | PASS |
| 3.1 Event waits in its queue through a broker restart (with mutation) | System test runs, 5.3 | PASS |
| 3.2 Notification consumer catches up | System test runs, 5.3 | PASS |
| 3.3 Ticketing catches up | System test runs, 5.3 | PASS |
| 3.4 Change made while the broker is down is delivered, no restart by hand | System test runs, 5.3 | PASS |
| 4.1 Consultation while the broker is down | System test runs, 5.3 | PASS |
| 4.2 Sign-in, purchase and validation while the broker is down | System test runs, 5.3 | PASS |
| 4.3 Access rules while the broker is down | System test runs, 5.3 | PASS |
| 5.1 CI step, logs, production never runs them | 5.1 | PASS |
| 5.2 `make test-system` recipe and docs; `make test` skips | 5.2, 5.4 | PASS |
| 5.3 Green run with every system test passing | 5.3 | PASS |
| 5.4 Broker healthcheck waits for its cookie; `make test-system` through `make` itself | 5.4 | PASS |
| Spec "Recovery verified on each run" | 5.1, 5.3 | PASS |
| Spec "A recovery test fails" | 5.1 (no `if` on the step, failure logs of the four services), 3.1 mutation (a failing test names itself) | PASS; not observed on a runner, since no run was made to fail on purpose |
| Spec "No stack configured" | 2.1, 5.2, 5.3 (backend job) | PASS |

- **DEFERRED:** none. Running `make test-system` through `make`, deferred at first, passed in 5.4.
- **Follow-ups outside this change:** none. The broker healthcheck and the Erlang cookie, at first left for its own
  change, were fixed here (5.4, TD-008).
- **Validation:** `openspec validate verify-broker-failure-recovery --strict`: exit 0, "Change 'verify-broker-failure-recovery' is valid"; every task is checked, 5.4 included.
