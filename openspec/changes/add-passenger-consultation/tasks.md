# Tasks

Test names below are the names the acceptance and failure tests carry. They live in these files:

- unit tests with fake stores: `core/tests/test_consultation_service.py`, plus the existing
  `core/tests/test_trip_timing.py` and `core/tests/test_schedule_service.py`;
- unit tests of the handlers without a database: `core/tests/test_consultation_api.py`;
- endpoint tests against real PostgreSQL: `core/tests/integration/test_consultation_endpoints.py`;
- query-plan tests at nominal volume: `core/tests/integration/test_consultation_performance.py`;
- contract tests: `tests/test_contracts.py`.

Tests inject the clock (`testsupport/clock.py`), and none sleeps or reads the real clock. Every `200` response in
the endpoint tests is validated against `core-v1.yaml` with `testsupport.contracts.validate_response`.

Before 1.1, check the base of the branch. `feat/add-passenger-consultation` must be on `feat/add-schedules-and-trips`
with `main` merged in, so that `openspec/specs/passenger-information/spec.md` exists. Also,
`test_nfr_com_08_event_compatibility_gate` fails on that base: the v1 event schemas of #93 and #98 meet the
versioning gate of #102. That is fixed on those branches, not here. Rebase once it is.

## 1. Contract and test seed support

- [x] 1.1 In `contracts/openapi/core-v1.yaml`, set `x-implemented: true` on `listLines`, `getLine`, `listStops`,
  `getStop`, `getLineTimetable`, `listStopDepartures` and `listDisruptions`. Add the descriptions of TD-011:
  - deactivated items readable by id, and the lists active only;
  - the literal, case-insensitive `name` match;
  - the notice rule;
  - departures of scheduled and cancelled trips, without each trip's last stop;
  - the line and stop filters and the derived status.

  Change no schema. Add `test_fr_inf_09_consultation_operations_public_and_implemented`. It checks, for each of
  the seven operations: `x-implemented` is true, `x-feature` is `FEAT-CORE-05`, there is no `security`, and the
  `400`, `404` and `503` codes are as declared (`LINE_NOT_FOUND`, `STOP_NOT_FOUND`, `VALIDATION_ERROR`,
  `DEPENDENCY_UNAVAILABLE`). Verify `python -m pytest tests/test_contracts.py -k "not compatibility_gate"`
  passes. (Refs: FR-INF-01, FR-INF-02, FR-INF-03, FR-INF-04, FR-INF-06, FR-INF-08, FR-INF-09, TD-011)
- [x] 1.2 Extend `testsupport/core_seed.py`:
  - `insert_trip` takes per-stop `expected_at`, `not_served` and `alternative_stop_id`, and a trip `status`;
  - new `insert_disruption(type, description, starts_at, ends_at=None, resolved_at=None, withdrawn_at=None,
    line_ids=(), stops=((stop_id, alternative_stop_id), ...), trip_ids=())` writes the disruption and its join
    rows, with the delay fields filled for a `delay`;
  - new `deactivate(connection, table, id)` for lines and stops.

  The existing callers stay unchanged. Verify `make test-integration` still passes `test_trip_endpoints.py`,
  `test_network_endpoints.py` and `test_core_schema.py`. (Refs: FR-INF-07, FR-INF-08)

## 2. Lines and stops

- [x] 2.1 In `core/network/`:
  - `NetworkRepository` gains `find_stop`, `find_line_or_none`, `search_stops(name)` and
    `active_lines_serving(stop_id)`. `search_stops` lists active stops whose name contains the text, ignoring
    case, with `%`, `_` and `\` escaped and an `ESCAPE` clause, ordered by name and id.
    `active_lines_serving` returns line ids ordered by code;
  - `NetworkService` gains `public_lines()`, `public_line(id)`, `public_stops(name)` and `public_stop(id)`. They
    raise `LineNotFound` or `StopNotFound` for unknown ids, return deactivated items by id, and list active items
    only (TD-002).

  Add unit tests `test_fr_inf_02_deactivated_line_returned_by_id_not_listed` and
  `test_fr_inf_03_deactivated_stop_has_no_lines` with a fake store, and verify `python -m pytest
  core/tests/test_consultation_service.py` passes. (Refs: FR-INF-01, FR-INF-02, FR-INF-03, TD-001, TD-002)
- [x] 2.2 Add the public handlers to `core/network/api.py`, without `require_auth`:
  - `GET /api/v1/lines`;
  - `GET /api/v1/lines/<line_id>`;
  - `GET /api/v1/stops`, where `name` must be 1-200 characters when present, or `400`;
  - `GET /api/v1/stops/<stop_id>`, answering `StopDetail`.

  Add integration tests:
  - `test_fr_inf_01_lines_listed_without_account`;
  - `test_fr_inf_09_token_on_public_read_ignored`, with an expired and a malformed token;
  - `test_fr_inf_02_line_stops_in_sequence`;
  - `test_fr_inf_02_deactivated_line_readable_not_listed`;
  - `test_fr_inf_02_unknown_or_malformed_line`;
  - `test_fr_inf_03_stops_searched_by_name`;
  - `test_fr_inf_03_search_text_matched_literally`;
  - `test_fr_inf_03_rejected_search_text`;
  - `test_fr_inf_03_stop_lists_active_lines`;
  - `test_fr_inf_03_deactivated_stop_readable`;
  - `test_fr_inf_03_unknown_or_malformed_stop`.

  Verify they pass with `make test-integration`. (Refs: FR-INF-01, FR-INF-02, FR-INF-03, FR-INF-09, TD-001,
  TD-002)

## 3. Disruptions

- [x] 3.1 Create `core/disruptions/` with `__init__.py`, `model.py`, `service.py`, `repository.py` and
  `api.py`. The service holds the derived status as a pure function (TD-005), and the repository holds the open
  predicate once. Add the unit test `test_fr_inf_08_disruption_status_derived`. It covers withdrawn, resolved
  by staff, a window ended without staff action (`resolved`), planned, active with no end, and the boundaries
  `now == starts_at` and `now == ends_at`. Verify `python -m pytest core/tests/test_consultation_service.py`
  passes. (Refs: FR-INF-07, FR-INF-08, TD-005)
- [x] 3.2 Implement `GET /api/v1/disruptions` in `core/disruptions/` and register the blueprint in
  `core/app.py`:
  - the repository statement `LIST_DISRUPTIONS` holds the open predicate and the `EXISTS` filters of TD-006;
  - `line_ids`, `stop_ids` and `trip_ids` are aggregated and sorted;
  - the list is ordered by `starts_at` and then `disruption_id`;
  - malformed `line_id` or `stop_id` answer `400`.

  Add integration tests:
  - `test_fr_inf_08_only_active_and_planned_listed`;
  - `test_fr_inf_08_filtered_by_line`;
  - `test_fr_inf_08_diversion_reaches_only_named_stops`;
  - `test_fr_inf_08_line_wide_disruption_reaches_every_stop`;
  - `test_fr_inf_08_line_wide_disruption_of_other_line_not_listed`;
  - `test_fr_inf_08_filtered_by_line_and_stop`;
  - `test_fr_inf_08_unknown_or_malformed_filter`.

  Verify they pass. (Refs: FR-INF-07, FR-INF-08, FR-INF-09, TD-001, TD-005, TD-006)

## 4. Timetable and notices

- [x] 4.1 Factor out the shared rules:
  - `winning_schedule(schedules, day)` into `core/schedules/model.py`, with `LineDays.winner` delegating to it;
  - `template_trips(schedule, line_stops, day)` out of `detail()` in `core/schedules/service.py`.

  Add `lisbon_day_bounds(day)` to `core/trips/timing.py`, built on `lisbon_instant`. Add the unit tests
  `test_nfr_dat_03_lisbon_day_bounds_on_dst_days` (25 hours on 2026-10-25, 23 hours on 2027-03-28, 24 hours on
  2026-12-07) and `test_fr_inf_04_timetable_and_reconciliation_share_winner`. Verify `python -m pytest
  core/tests/test_trip_timing.py core/tests/test_schedule_service.py` passes with the existing tests unchanged.
  (Refs: FR-INF-04, FR-INF-05, NFR-DAT-03, TD-003, TD-004)
- [x] 4.2 Add the notice query `TIMETABLE_NOTICES` to the disruption repository (TD-004):
  - the line;
  - not withdrawn;
  - a non-empty effective window `[starts_at, LEAST(ends_at, resolved_at))`;
  - an overlap with the day bounds, or a `disruption_trips` trip of the line on that service day.

  Notices are ordered by `starts_at` and then `disruption_id`, with the derived status. Expose it through a
  disruption reader that the timetable service depends on through a `Protocol`. Add integration tests:
  - `test_fr_inf_07_notice_during_day`;
  - `test_fr_inf_07_notice_through_trip_past_midnight`;
  - `test_fr_inf_07_next_day_disruption_not_notice`;
  - `test_nfr_dat_03_notice_day_bounds_on_dst_days`;
  - `test_fr_inf_07_resolved_and_withdrawn_notices`;
  - `test_fr_inf_07_resolved_before_start_never_notice`;
  - `test_fr_inf_07_other_lines_disruption_not_notice`.

  Verify they pass. (Refs: FR-INF-07, NFR-DAT-03, TD-004, TD-005)
- [x] 4.3 Implement `GET /api/v1/lines/<line_id>/timetable?date=` in `core/schedules/api.py` and a timetable
  method on `ScheduleService`:
  - `date` is required and parsed with `parse_date`, or `400`;
  - an unknown line answers `404 LINE_NOT_FOUND`;
  - a deactivated line gets the empty timetable;
  - the winner's template trips come from `template_trips`, plus the notices.

  Add integration tests:
  - `test_fr_inf_04_highest_priority_schedule_applies`;
  - `test_fr_inf_05_timetable_stop_times_follow_travel_times`;
  - `test_fr_inf_04_no_schedule_applies`;
  - `test_nfr_dat_03_timetable_trip_past_midnight`;
  - `test_nfr_dat_03_timetable_on_dst_days`;
  - `test_fr_inf_04_deactivated_line_timetable_empty`;
  - `test_fr_inf_04_unknown_line_or_rejected_date`.

  Verify they pass. (Refs: FR-INF-04, FR-INF-05, FR-INF-09, NFR-DAT-03, TD-002, TD-003)

## 5. Next departures

- [x] 5.1 Implement `GET /api/v1/stops/<stop_id>/departures` in `core/trips/`:
  - the repository statement `STOP_DEPARTURES` of TD-007;
  - a service method that checks the stop through `find_stop` (404, or empty items when deactivated) and
    defaults `from` to the clock;
  - handler parsing: `from` with `parse_instant`, and `limit` as an integer from 1 to 50, default 10;
  - `local_time` rendered with the existing `local_time`.

  Add integration tests:
  - `test_fr_inf_06_departures_across_lines`;
  - `test_fr_inf_06_delayed_trip_ordered_by_expected_time`;
  - `test_fr_inf_06_gone_departures_not_listed`;
  - `test_fr_inf_07_cancelled_withdrawn_and_not_served_departures`;
  - `test_fr_inf_06_last_stop_not_a_departure`;
  - `test_fr_inf_06_limit_and_from`;
  - `test_fr_inf_06_rejected_query_values`;
  - `test_nfr_dat_03_departure_past_midnight`;
  - `test_nfr_dat_03_departures_across_dst_changes`;
  - `test_fr_inf_06_deactivated_unknown_or_malformed_stop`.

  Verify they pass. (Refs: FR-INF-06, FR-INF-07, FR-INF-09, NFR-DAT-03, TD-001, TD-002, TD-007)
- [x] 5.2 Add a "Passenger consultation" section to `README.md`. It lists the seven public reads with a `curl`
  example each, the deactivated-item rule, the disruption filters, and the alternative-stop limitation (TD-008).
  Verify the `curl` examples run against `make compose-up` and answer `200`.
  (Refs: FR-INF-01, FR-INF-06, FR-INF-08, TD-008)

## 6. Failure behaviour and performance

- [x] 6.1 Add the failure tests for the seven reads:
  - `test_nfr_prf_01_consultation_reads_unavailable_return_503` in `core/tests/test_consultation_api.py`: an
    unreachable database URL answers `503 DEPENDENCY_UNAVAILABLE` with the request's `correlation_id`, and the
    body matches the contract;
  - `test_nfr_prf_01_slow_consultation_query_returns_503` in the integration tests: another connection holds an
    `ACCESS EXCLUSIVE` lock on `trip_stop_times`, and then on `lines`, so the departures read and the line read
    exceed the 150 ms statement timeout and answer `503` instead of a late `200`.

  Verify both pass. (Refs: NFR-PRF-01, FR-INF-09)
- [x] 6.2 Add `testsupport/consultation_volume.py` (TD-010):
  - `nominal_sql(start: date)` returns one set-based script: 20 lines of 25 stops over 400 stops, one
    published 90-day schedule per line with 55 departures, the trips and stop times of those days, and 40 mixed
    disruptions;
  - the script refuses to run when `lines` holds rows;
  - `python -m testsupport.consultation_volume --start YYYY-MM-DD` prints it.

  Add the integration test `test_nfr_prf_05_nominal_volume_seeded_once`. It checks the counts (lines, stops,
  trips about 99k, stop times about 2.5M) and that a second run fails without adding rows. Verify it passes and
  note the seeding time in `review.md`. (Refs: NFR-PRF-01, NFR-PRF-05, TD-010)
- [x] 6.3 Add `test_nfr_prf_01_consultation_queries_use_indexes` in
  `core/tests/integration/test_consultation_performance.py`:
  - a module-scoped database seeded with the nominal volume, then `ANALYZE`;
  - `EXPLAIN (FORMAT JSON)` of `STOP_DEPARTURES`, `TIMETABLE_NOTICES` and `LIST_DISRUPTIONS` (with a stop
    filter), with representative parameters;
  - it fails on any `Seq Scan` node on `trips` or `trip_stop_times`.

  Verify it passes in `make test-integration`. (Refs: NFR-PRF-01, NFR-PRF-05, TD-009)
- [x] 6.4 Add `tests/performance/consultation_load.py`, standard library only (TD-009):
  - 10 workers spread requests evenly over the seven reads, with ids discovered through `listLines` and
    `getLine`;
  - a warm-up, then a fixed request count per read;
  - it prints count, median and p95 per read, and exits `1` if any p95 is above 200 ms or any response is not
    `200`.

  Add the `make test-performance` target. It pipes the generator into `docker compose exec -T core-db psql`
  and runs the script against `http://localhost:8000`. Document both in the README section of 5.2, including
  `docker compose down -v` to reset. Exclude `tests/performance/` from the default pytest collection. Run it
  against `make compose-up` and record the per-read p95 in `review.md`. (Refs: NFR-PRF-01, NFR-PRF-05, TD-009,
  TD-010)

## 7. Integration checks and review

- [x] 7.1 Run `make validate`, `make test-integration`, `python -m ruff check` and `openspec validate
  add-passenger-consultation --strict`. Check that the web's consultation screens work against core on `make
  compose-up`: lines, a line with its timetable, a stop with departures, and disruptions filtered by stop.
  Verify all commands exit `0`, apart from the inherited compatibility-gate failure until the base is rebased.
  (Refs: FR-INF-01, FR-INF-04, FR-INF-06, FR-INF-08, NFR-PRF-01)
- [x] 7.2 Write `review.md` in this change folder, with Claim, Command, Exit code and Verdict (PASS or DEFERRED)
  for each requirement and task. Expected DEFERRED claims, each with its follow-up:
  - departures of diverted trips at their alternative stop (CORE-06, #53; TD-008);
  - ticket validation at the alternative stop (TKT-05, #37; TD-008);
  - labelling timetable rows by `stop_id` in the web (follow-up issue for FEAT-WEB);
  - the load measurement as a CI gate (TD-009: on demand by design).

  (Refs: NFR-PRF-01, NFR-PRF-05, FR-INF-07)

## Workflow follow-up

- Rebase onto `main` once #93 and #98 merge, and confirm the event compatibility gate passes.
- Tell the web owner in the pull request that the seven reads are now implemented with no contract shape
  change. Open the web follow-up issue for labelling timetable rows by `stop_id`.
- Confirm that the comments on #53 (alternative-stop timing) and #37 (`STOP_OUTSIDE_TRIP` at the alternative
  stop) are linked from `review.md`.
- Archive the change as the last commit of the implementation pull request, after a human asks.
