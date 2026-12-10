# Tasks

## 1. Shared client and configuration

- [x] 1.1 Add `infra/demo/client.py` with `load_config`, `ApiClient`, `ApiError`, `sign_in` and
  `sign_in_staff` as TD-005 describes, using only the standard library. `ApiClient` takes an injectable opener,
  so tests need no network. It maps the backends to `/api/core`, `/api/ticketing` and `/api/notification`, and
  sends the run's `X-Correlation-Id` on every request. Its default timeout is 10 s. It raises `ApiError` with
  `error.code` and `correlation_id` from the error body. For a timeout, a refused connection or a body that
  is not JSON, it raises `ApiError` with the run's own correlation id. `load_config` names a missing variable
  without printing any value, and refuses a password starting with `replace-with-`. Add `infra` to ruff's
  `known-first-party`. Verify: these tests in `tests/test_demo_seed.py` pass:
  `test_nfr_sec_02_missing_variable_is_named_without_value`, `test_nfr_sec_02_placeholder_password_is_refused`,
  `test_nfr_dep_03_error_body_gives_code_and_correlation_id`,
  `test_nfr_dep_03_timeout_is_reported_with_run_correlation_id` and
  `test_nfr_dep_03_every_request_carries_run_correlation_id`. `make lint` also passes. (Refs: NFR-SEC-02,
  NFR-DEP-03, NFR-COM-05, TD-005, TD-008, TD-009, TD-010)
- [x] 1.2 Add `DEMO_BASE_URL=http://localhost:8080`, `DEMO_PASSENGER_EMAIL=demo.passenger@example.org` and
  `DEMO_PASSENGER_PASSWORD=replace-with-demo-passenger-password` to `.env.example`, with a comment on their
  use. Extend the `STAFF_BOOTSTRAP_*` comment to name the demo scripts as readers. Verify:
  `test_nfr_sec_02_demo_variables_listed_with_dummy_values` passes, and `make validate` still renders
  `docker compose --env-file .env.example config`. (Refs: NFR-SEC-02, NFR-DEP-05, TD-009)

## 2. Seed data and plan

- [x] 2.1 Add `infra/demo/seed.py` with the data constant and `build_plan(service_day)` from design.md's
  "Seed data":
  - 22 fictional stops with coordinates, the interchanges `Central Square`, `Riverside Station` and
    `Market Hall`, and a few stops placed next to a stop of another line;
  - lines `10`, `20`, `30` and `40` with their travel times and capacities;
  - `Demo weekdays` and `Demo weekends` per line, with the departures of the table, from
    `service_day` to `service_day + 29`;
  - the three ticket types;
  - the passenger's follows: line `10` and stop `Market Hall`.

  Verify: these tests pass:
  - `test_nfr_dep_03_plan_has_four_lines_and_three_interchanges`
  - `test_nfr_dep_03_plan_departures_and_travel_times_within_core_limits` (every departure from 00:00 to
    23:59, travel times start at 0, never decrease and stay at most 1440)
  - `test_nfr_dat_03_plan_has_trips_past_midnight` (the last arrival of lines 20 and 40 is after 24:00)
  - `test_nfr_dep_03_line_40_has_a_trip_under_way_every_minute`
  - `test_nfr_dep_03_plan_has_a_line_with_capacity_10`
  - `test_nfr_dep_03_schedule_window_is_30_days_from_service_day` (2026-12-10 gives 2027-01-08)
  - `test_nfr_dep_03_weekday_and_weekend_schedules_share_no_day`

  (Refs: NFR-DEP-03, NFR-DAT-03, TD-002, TD-004, TD-011)

## 3. Reconcile, command line and documentation

- [x] 3.1 Implement `reconcile` for the staff part, following TD-003 and TD-006:
  - stops are matched by name among active stops;
  - lines are matched by code, ignoring letter case. `409 LINE_CODE_TAKEN` triggers a re-read, and a
    deactivated line stops the run with an error naming it. A line whose stops or travel times differ gets a
    warning and no `PATCH`;
  - schedules are matched by name within their line. A draft is published with a 60 s timeout, one schedule
    after another. A published schedule is skipped, with a warning when its `valid_to` is past. A withdrawn
    one gets a warning and is not recreated;
  - ticket types are matched by name among active types. Each create sends a fresh random
    `Idempotency-Key`.

  Verify: these tests pass with a fake client:
  - `test_nfr_dep_03_existing_stop_is_not_created`
  - `test_nfr_dep_03_line_code_taken_is_treated_as_existing`
  - `test_nfr_dep_03_deactivated_line_stops_the_run`
  - `test_nfr_dep_03_differing_line_is_warned_not_patched`
  - `test_nfr_dep_03_draft_schedule_is_published`
  - `test_nfr_dep_03_published_schedule_is_skipped`
  - `test_nfr_dep_03_expired_schedule_is_warned`
  - `test_nfr_dep_03_withdrawn_schedule_is_warned_not_recreated`
  - `test_nfr_dep_03_publication_uses_60_second_timeout`
  - `test_nfr_dep_03_existing_ticket_type_is_not_created`
  - `test_nfr_dep_03_ticket_type_create_sends_fresh_idempotency_key`

  (Refs: NFR-DEP-03, NFR-COM-06, TD-003, TD-006, TD-010, TD-011)
- [x] 3.2 Implement the passenger part:
  - register `Demo Passenger`, where `409 EMAIL_ALREADY_REGISTERED` means the account exists;
  - sign in;
  - read the passenger's subscriptions with `GET /api/v1/subscriptions`. Keep an active one. Warn about a
    paused one and leave it paused. Otherwise subscribe to line `10` and stop `Market Hall`, where `409` still
    means the subscription exists;
  - `PUT` all four event types as preferences on every run.

  Verify: these tests pass:
  - `test_nfr_dep_03_registered_passenger_is_treated_as_existing`
  - `test_nfr_dep_03_existing_subscription_is_kept`
  - `test_nfr_dep_03_paused_subscription_is_warned_not_resumed` (real run and dry run)
  - `test_nfr_dep_03_preferences_are_always_put`

  (Refs: NFR-DEP-03, NFR-COM-06, TD-003, TD-006)
- [x] 3.3 Implement `main`:
  - read the clock (service day in Europe/Lisbon) and the environment only here;
  - print the run's correlation id, then one line per entity (created, exists, published, skipped or
    warning), then a summary with counts;
  - with `--dry-run`, send no create, publication or `PUT`;
  - exit 0 on success with or without warnings, 1 on an API error (printing method, path, status,
    `error.code` and `correlation_id`), and 2 on a configuration error.

  Verify: these tests pass:
  - `test_nfr_dep_03_dry_run_sends_no_writes`
  - `test_nfr_dep_03_api_error_exits_1_with_code_and_correlation_id`
  - `test_nfr_dep_03_configuration_error_exits_2`
  - `test_nfr_dep_03_second_run_creates_nothing` (the fake client starts from the state the first run left)
  - `test_nfr_sec_02_output_never_contains_password_or_token`

  (Refs: NFR-DEP-03, NFR-SEC-02, TD-007, TD-009, TD-010, TD-011)
- [x] 3.4 Add the `demo-seed` target to the `Makefile` and `.PHONY`. It loads `$(DEMO_ENV_FILE)` (default
  `.env`) with `set -a`, then runs `python -m infra.demo.seed $(ARGS)`. Verify: `make -n demo-seed
  ARGS=--dry-run` prints the env-file load and the module call, and `make validate` passes. (Refs: NFR-DEP-03,
  NFR-SEC-02, TD-008, TD-009)
- [x] 3.5 Add the README section "Demo data". It covers:
  - what the seed creates: lines, interchanges, schedules and their window, ticket types and the passenger;
  - the variables and where production keeps them;
  - `--dry-run` first, then the local and production commands;
  - that the second run creates nothing, and that a failed run is simply run again (no retries, TD-010);
  - one seed at a time;
  - the recovery path from design.md.

  Verify: group 4 follows the section's commands as written. (Refs: NFR-DEP-03, NFR-SEC-02, TD-007, TD-010)

## 4. Integration checks

- [x] 4.1 Run the seed locally. Start a fresh stack with `make compose-up` (first check with `ss -ltn` that its
  host ports are free), then run `make dev-keys` and the staff bootstrap and set the `DEMO_*` values in `.env`.
  Run `make demo-seed ARGS=--dry-run`, then `make demo-seed` twice. Verify: the second run's summary shows 0
  created. Four lines and 22 stops are listed through `/api/core`. A line-40 trip under way now is listed by
  `GET /api/core/api/v1/trips`, and ticketing answers `GET /api/ticketing/api/v1/trips/{trip_id}/occupancy`
  for it, which shows the trips reached ticketing through events. The demo passenger has two subscriptions.
  Output is in review.md. (Refs: NFR-DEP-03, TD-001, TD-003, TD-004)
- [x] 4.2 Run the CI checks: `make test`, `make lint`, `openspec validate seed-demo-data --strict` with the local
  CLI, and `npx -y @fission-ai/openspec@latest validate --all --strict`. Verify: all exit 0. review.md names both
  CLI versions. (Refs: NFR-DEP-03, NFR-MNT-02)
- [ ] 4.3 A team member who holds the production credentials runs the seed against production, following the
  README: after the merge is deployed, from the deploy checkout `/opt/metroisjustabus`, dry run, review the
  plan, then the real run. Verify: review.md has the dry-run plan, the run's output and summary, the seed's
  commit, and the commit from production's `GET /version`. If the run has not happened before archive, the
  claim is DEFERRED with the run as its follow-up, and issue #148 stays open until it is recorded. (Refs:
  NFR-DEP-03, NFR-SEC-02, TD-007)

## 5. Review

- [x] 5.1 Write `openspec/changes/seed-demo-data/review.md`. Give every claim of groups 1-4 a PASS or DEFERRED
  verdict, with its command, exit code and rationale. Record the no-retry exception to invariant 11 and
  NFR-COM-05 (TD-010) as a team decision, not a failure. Report any drift between README, `.env.example` and
  what was delivered. Verify: every task above has a review.md entry, and `openspec validate seed-demo-data
  --strict` passes. (Refs: NFR-DEP-03, NFR-SEC-02, NFR-MNT-02)

## Workflow follow-up

- Archive the change as the last commit of the implementation PR, when a human asks, after review.md is complete.
- Tell the author of #149 that `infra/demo/client.py` is available to import, once this change is merged.
