# Tasks

## 1. Preconditions

- [x] 1.1 Rebase this branch on `main` once PR #177 (`secure-broker-access`) is merged. Verify: `git log main` contains #177, and `docker-compose.yml` has the `broker` network and the per-client `RABBITMQ_URL`s (Refs: NFR-TST-02)
- [x] 1.2 On a local disposable stack, confirm the facts the tests rely on: publishing a schedule today with a departure a few minutes before now creates a running trip that validation accepts; a departure written past 24:00 on the previous service day works around midnight; the capacity override writes `core.trip.updated` and ticketing's occupancy reports the new capacity; `rabbitmqctl -q list_queues name messages` in the `rabbitmq` container shows a waiting event without a password. Verify: commands and output in `review.md`; if any differs, update design TD-004 or TD-005 before continuing (Refs: NFR-TST-06, NFR-DAT-03, TD-004, TD-005)

## 2. Test support

- [x] 2.1 Add the `system` marker to `pyproject.toml` and `testsupport/system.py` with the guard of TD-002 (skip without `SYSTEM_TEST_COMPOSE`; fail without `SYSTEM_TEST_DISPOSABLE_STACK=yes` or with `SYSTEM_TEST_BASE_URL` off `localhost`/`127.0.0.1`), the Compose wrapper (`stop`, `start`, `restart`, `up -d --wait`, `exec`), an `ApiClient` from `infra/demo/client.py` on the base URL, and `wait_until(check, deadline)`; add the keyword `with_status=False` to `ApiClient.request` in `infra/demo/client.py` (TD-001), returning `(status, body)` when `True`. Verify: unit tests in `tests/test_system_support.py`, `test_nfr_tst_06_system_tests_skip_without_stack`, `test_nfr_tst_06_system_tests_refuse_non_disposable_stack` `test_nfr_tst_06_wait_until_reports_last_value_on_deadline` (with an injected clock) and `test_nfr_tst_06_api_client_returns_status_on_request` (with a stub opener) pass, and the existing tests of `infra/demo` still pass unchanged (Refs: NFR-TST-06, NFR-DEP-02, TD-001, TD-002, TD-003)
- [x] 2.2 Add the seeding helpers of TD-004 (staff sign-in, stops, line, schedule with the next and the later departure, passenger registration and subscription) and a session fixture that checks every service is healthy at the start and at the end (TD-006). Verify: `test_nfr_dat_03_departures_roll_over_to_next_service_day` shows, with an injected clock, that near midnight the departures fall on the next service day as local `HH:MM` and that the schedule covers that day, and the fixture runs green on a local disposable stack (output in `review.md`) (Refs: NFR-TST-02, NFR-DAT-03, TD-004, TD-006)

## 3. Recovery tests

- [x] 3.1 `test_nfr_rel_02_event_waits_in_queue_through_broker_restart`: stop `notification-worker`, register a disruption on the followed line, wait until `notification.core-events.v1` holds it, restart `rabbitmq`, start the worker, and expect exactly one notification within 60 s. Verify: passes on a local disposable stack, and fails when the queue is purged after the check (mutation, output in `review.md`) (Refs: NFR-REL-02, NFR-TST-06, NFR-AVL-04, TD-003, TD-005, TD-006)
- [x] 3.2 `test_nfr_avl_04_notification_consumer_catches_up_after_downtime`: with `notification-worker` stopped, register a disruption, start the worker, expect exactly one notification within 60 s. Verify: passes on a local disposable stack (Refs: NFR-AVL-04, NFR-REL-02, NFR-TST-06, TD-005)
- [x] 3.3 `test_nfr_avl_04_ticketing_catches_up_after_downtime`: read capacity 50 for a later trip, stop `ticketing`, override the capacity to 70, start `ticketing`, expect capacity 70 within 60 s. Verify: passes on a local disposable stack (Refs: NFR-AVL-04, NFR-REL-02, NFR-TST-06, TD-005)
- [x] 3.4 `test_nfr_rel_02_change_made_while_broker_down_is_delivered`: stop `rabbitmq`, register a disruption (expect `201`), start `rabbitmq`, expect exactly one notification within 60 s without restarting any other container. Verify: passes on a local disposable stack (Refs: NFR-REL-02, NFR-AVL-02, NFR-TST-06, TD-003)

## 4. Availability tests

- [x] 4.1 `test_nfr_avl_02_consultation_while_broker_down`: with `rabbitmq` stopped, read lines, the seeded line's timetable, a stop's departures and a trip from core; each answers `200` with the seeded data. Verify: passes on a local disposable stack (Refs: NFR-AVL-02, NFR-TST-06, NFR-TST-02)
- [x] 4.2 `test_nfr_avl_02_purchase_and_validation_while_broker_down`: make ticketing hold the next departure's trip, stop `rabbitmq`, sign in, buy a ticket (`201`), wait until the trip has started (TD-004) and validate the ticket on it (`200`, `decision` `accepted`), each with an `Idempotency-Key`; occupancy counts the boarding within 60 s. Verify: passes on a local disposable stack (Refs: NFR-AVL-02, NFR-TST-06, NFR-TST-02)
- [x] 4.3 `test_nfr_avl_02_access_rules_apply_while_broker_down`: with `rabbitmq` stopped, a purchase without a token answers `401` and the passenger's ticket list is unchanged. Verify: passes on a local disposable stack (Refs: NFR-AVL-02, NFR-SEC-01, NFR-TST-06)

## 5. Pipeline and local run

- [x] 5.1 Add the `Run broker failure and recovery tests` step of TD-007 to `container-build-and-deploy-check` after `Check broker isolation and permissions`, and add `rabbitmq`, `core-worker`, `ticketing` and `notification-worker` to `Show service logs on failure`. Verify: `test_nfr_tst_06_dev_deploy_runs_failure_recovery_tests` in `tests/test_deployment_config.py` asserts the step, its position, its variables and the logs; `test_nfr_tst_06_production_never_runs_system_tests` asserts `deploy-production` sets none of the `SYSTEM_TEST_` variables (Refs: NFR-TST-06, NFR-TST-02, NFR-DEP-02, TD-002, TD-007)
- [ ] 5.2 Add `make test-system` (TD-008) and document it in `docs/broker-topology.md` and the README's test levels. Verify: the documented commands run as written on a local disposable stack, with output in `review.md`, and `make test` still reports the system tests as skipped (Refs: NFR-TST-02, NFR-TST-06, TD-008)
- [ ] 5.3 Push the branch and let `Container Build & Development Deployment` run. Verify: the run is green, the log shows every system test passing, and the run link is in `review.md` (Refs: NFR-TST-06, NFR-TST-02, TD-007)

## 6. Review

- [ ] 6.1 Write `review.md` in the change folder with a PASS or DEFERRED verdict for each claim of the specs and tasks above, and a reason and follow-up for each DEFERRED claim. Verify: `openspec validate verify-broker-failure-recovery --strict` passes and every task above is checked or deferred in `review.md` (Refs: NFR-TST-06, NFR-TST-02, NFR-AVL-02, NFR-REL-02, NFR-AVL-04)
