# Review: add-passenger-consultation

Evidence collected while applying the change. Every row comes from a command run in the apply session,
on branch `feat/add-passenger-consultation`, with the project venv (Python 3.12). Integration runs use
`make test-integration`: throwaway PostgreSQL 17 and RabbitMQ 4 containers.

## Task evidence

| Task | Claim | Command | Exit code | Verdict |
|---|---|---|---|---|
| 1.1 | The seven FEAT-CORE-05 operations are `x-implemented: true`, public, declare their 400/404/503 codes, and their descriptions state the rules of TD-011; no schema changed | `python -m pytest tests/test_contracts.py -k "not compatibility_gate"` (175 passed) | 0 | PASS |
| 1.2 | `core_seed.py` gains per-stop `expected_at`, `not_served` and `alternative_stop_id`, a `status` on `seed_trip`, `insert_disruption` and `deactivate`; existing callers unchanged | `pytest -m integration core/tests/integration/test_trip_endpoints.py core/tests/integration/test_network_endpoints.py core/tests/integration/test_core_schema.py ticketing/tests/integration/test_core_trip_contract.py` against PostgreSQL 17 (122 passed) | 0 | PASS |
| 2.1 | `NetworkRepository` gains `find_stop`, `find_line_or_none`, `search_stops` and `active_lines_serving`; `NetworkService` gains the four public reads; deactivated items readable by id, not listed, and a deactivated stop has no lines | `python -m pytest core/tests/test_consultation_service.py` (`test_fr_inf_02_deactivated_line_returned_by_id_not_listed`, `test_fr_inf_03_deactivated_stop_has_no_lines`: 2 passed) | 0 | PASS |
| 2.2 | `GET /api/v1/lines`, `/lines/{id}`, `/stops` and `/stops/{id}` answer without a token, ignore expired or malformed tokens, keep deactivated items readable by id and unlisted, match `name` literally and case-insensitively, and answer 400/404 with the request's correlation id | `pytest -m integration core/tests/integration/test_consultation_endpoints.py` (11 tests of 2.2 passed) | 0 | PASS |
| 3.1 | `core/disruptions/` (model, service, repository, api) exists; `derived_status` is one pure function over the row and `now` (withdrawn, resolved by staff, window ended → resolved, planned, active, boundaries `now == starts_at` → active and `now == ends_at` → resolved); the open predicate is the one `OPEN` constant | `python -m pytest core/tests/test_consultation_service.py` (`test_fr_inf_08_disruption_status_derived`: 3 passed) | 0 | PASS |
| 3.2 | `GET /api/v1/disruptions` is registered and public; it lists only active and planned disruptions by `starts_at`, with sorted scope arrays, the `line_id` filter, the TD-006 `stop_id` rule (named stops, or line-wide on an active line serving the stop; the alternative stop and deactivated lines do not count), both filters together, `200 []` for unknown ids and `400` for malformed ones | `pytest -m integration core/tests/integration/test_consultation_endpoints.py -k fr_inf_08` (7 passed) | 0 | PASS |
| 4.1 | `winning_schedule` lives in `core/schedules/model.py` and `LineDays.winner` delegates to it; `template_trips` is factored out of `detail()`; `lisbon_day_bounds` gives 25 h on 2026-10-25, 23 h on 2027-03-28 and 24 h otherwise; existing tests unchanged | `python -m pytest core/tests/test_trip_timing.py core/tests/test_schedule_service.py` (12 passed, incl. `test_nfr_dat_03_lisbon_day_bounds_on_dst_days`, `test_fr_inf_04_timetable_and_reconciliation_share_winner`); regression: `pytest -m integration core/tests/integration/test_schedule_endpoints.py` (64 passed) | 0 | PASS |
| 4.2 | `TIMETABLE_NOTICES` returns the line's non-withdrawn disruptions with a non-empty effective window that overlaps the Lisbon day or name a trip of that service day, ordered by `starts_at`, with derived status, through a `NoticeReader` protocol: day-only matches, past-midnight trip, next day excluded, DST day bounds (25 h / 23 h), resolved kept over its window, withdrawn and resolved-before-start never, other lines excluded | `pytest -m integration core/tests/integration/test_consultation_endpoints.py -k "fr_inf_07 or nfr_dat_03_notice"` (7 passed) | 0 | PASS |
| 4.3 | `GET /api/v1/lines/{id}/timetable?date=` is public; the highest-priority published schedule's template trips are listed by departure with stop times from current travel times; `schedule_id` null when none applies (outside window, other weekday, draft/withdrawn only); `24:35` past midnight; DST days unshifted; deactivated line empty; 404 unknown line, 400 malformed id or missing/invalid date | `pytest -m integration core/tests/integration/test_consultation_endpoints.py -k "fr_inf_04 or fr_inf_05 or nfr_dat_03_timetable"` (7 passed) | 0 | PASS |
| 5.1 | `GET /api/v1/stops/{id}/departures` is public; `STOP_DEPARTURES` lists stop times at or after `from` (default: clock) of scheduled and cancelled trips across lines, by `expected_at` then `trip_id`, never a last stop or a withdrawn trip, with `not_served`/`alternative_stop_id` as stored and none at the alternative stop; `limit` 1-50, default 10; `from` needs a time zone; `24:35` and DST instants as stored; deactivated stop empty, unknown 404, malformed 400 | `pytest -m integration core/tests/integration/test_consultation_endpoints.py -k "fr_inf_06 or departure or nfr_dat_03_departure"` (10 passed; the first run failed 2 tests on test defects, see Rework) | 0 | PASS |
| 5.2 | README "Passenger consultation" lists the seven public reads, the deactivated-item rule, stop search, timetable and departure rules, the disruption filters and the alternative-stop limitation (TD-008); its `curl` block runs as written after the README's staff, network and schedule blocks and every read answers `200` (`["Marquês de Pombal"]` for `name=marq`, timetable `[true,["07:15","23:30"],0]`) | replay of the README blocks (staff bootstrap, network, line 728 schedule, consultation block verbatim) plus `curl -w %{http_code}` per read, on the `metro-perf` compose stack of 6.4 | 0 | PASS |
| 6.1 | With an unreachable database, all seven reads answer `503 DEPENDENCY_UNAVAILABLE` with the request's correlation id and a contract-valid body; malformed input is rejected with 400 before any database access; with `trip_stop_times` or `lines` held by an `ACCESS EXCLUSIVE` lock, the departures and line reads hit the 150 ms statement timeout and answer 503, having answered 200 just before | `python -m pytest core/tests/test_consultation_api.py` (15 passed); `pytest -m integration core/tests/integration/test_consultation_endpoints.py -k slow_consultation` (1 passed) | 0 | PASS |
| 6.2 | `testsupport/consultation_volume.py` emits one set-based script (400 stops, 20 lines of 25 with 100 interchange stops, 20 published 90-day schedules of 55 departures, 99,000 trips, 2,475,000 stop times, 40 disruptions: 10 resolved, 10 withdrawn, 20 starting after the start date); a second run fails with `RaiseException` and adds no rows; `python -m testsupport.consultation_volume --start YYYY-MM-DD` prints it. **Seeding time: 80 s** (module setup, `--durations`, local PostgreSQL 17 container), above the design's 20-40 s estimate; the days are not cut, see Findings | `pytest -m integration --durations=1 core/tests/integration/test_consultation_performance.py` (2 passed; the first run failed the refusal check on a script defect, see Rework) | 0 | PASS |
| 6.3 | At nominal volume after `ANALYZE`, `EXPLAIN (FORMAT JSON)` of `STOP_DEPARTURES`, `TIMETABLE_NOTICES` and `LIST_DISRUPTIONS` (stop filter on an interchange stop) shows no `Seq Scan` on `trips` or `trip_stop_times`, and each uses an index | same run, `test_nfr_prf_01_consultation_queries_use_indexes` | 0 | PASS |
| 6.4 | `tests/performance/consultation_load.py` (standard library only) and `make test-performance` exist; `tests/performance/` is excluded from pytest collection; README documents the run and the `down -v` reset. Measured against the compose stack of this commit (core image `e62b533` plus working tree), seeded with the nominal volume (seeding 1 min 25 s; a second seeding run exits 3 and leaves 99,000 trips): 10 workers, 300 requests per read after a 20-per-read warm-up, **no non-200**. p95 / median ms: listLines 60.2 / 38.6, getLine 52.5 / 31.2, listStops 46.0 / 29.9, getStop 52.2 / 32.7, getLineTimetable 84.8 / 56.8, listStopDepartures 53.5 / 36.1, listDisruptions 51.4 / 32.7. Every p95 is under the 200 ms budget and under NFR-PRF-01's 500 ms | the two steps of `make test-performance`, run with `docker compose -p metro-perf --env-file <scratch env from infra/dev_keys.py>` because the local `.env` predates `RABBITMQ_DEFAULT_USER` and the default project's volumes hold local data; `python -m pytest --co -q` (751 collected, none from `tests/performance/`) | 0 | PASS |
| 7.1 | The whole repository passes its checks: integration suite of every component, unit tests, lint, compose config and strict OpenSpec validation; the web's consultation screens work against core on compose | Re-run on `3051efd` (after merging `main` at #98 and #121): `make test-integration` with its own container names and ports (441 passed, 1 skipped); `make validate` steps: `EVENT_CONTRACT_BASE_REF=71260e1 python -m pytest -m "not integration"` (778 passed, including `test_nfr_com_08_event_compatibility_gate`; the base ref is set as CI sets it), `python -m ruff check` (exit 0), `docker compose --env-file .env.example config` (exit 0); `openspec validate add-passenger-consultation --strict` (exit 0). CI on the same head is green: [run 48198574189](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48198574189) (Backend Quality & Tests, Frontend Build & Lint, OpenSpec, Container Build). The web screens were checked before the merges: headless Firefox screenshots of `/lines`, `/lines/{728}` (stops in order, timetable with `00:10 (next day)`), `/stops/{stop}` (stop-filtered active diversion, 10 next departures) and `/disruptions` on the `metro-perf` stack; #121's change to the timetable rows is covered by its web tests in the Frontend job | 0 | PASS |
| 7.2 | This review records a Claim, Command, Exit code and Verdict for every task and requirement, the deferred claims with follow-ups, the rework and the findings | this file | n/a | PASS |

## Requirement verdicts

| Requirement | Claim | Evidence (tests) | Verdict |
|---|---|---|---|
| FR-INF-01 (Must) | Anyone lists the active lines by code | `test_fr_inf_01_lines_listed_without_account`; web Lines screen on compose (7.1) | PASS |
| FR-INF-02 (Must) | A line shows its stops in sequence with travel minutes; deactivated lines readable by id, not listed | `test_fr_inf_02_*` (4 tests: 1 unit, 3 integration) | PASS |
| FR-INF-03 (Must) | Stops are listed and searched by name, literally and ignoring case; a stop shows the active lines serving it | `test_fr_inf_03_*` (7 tests: 1 unit, 6 integration) | PASS |
| FR-INF-04 (Must) | The timetable for a date follows the highest-priority published schedule covering it, shared with reconciliation | `test_fr_inf_04_*` (5 tests: 1 unit, 4 integration) | PASS |
| FR-INF-05 (Must) | Template trips carry the time at every stop from the line's current travel times; trips of a line on a date stay served by `listTrips` (FEAT-CORE-01) | `test_fr_inf_05_timetable_stop_times_follow_travel_times`, `test_nfr_com_03_trips_filtered_by_line_and_service_days` (existing) | PASS |
| FR-INF-06 (Should) | Next departures at a stop across lines, by expected time, limit and from, never a last stop | `test_fr_inf_06_*` (7 integration tests) | PASS |
| FR-INF-07 (Must) | Timetable notices, cancelled and not-served departures, and derived disruption status reflect known changes | `test_fr_inf_07_*` (7 integration tests), `test_fr_inf_08_disruption_status_derived` | PASS, except departures at the alternative stop: DEFERRED below |
| FR-INF-08 (Must) | Active and planned disruptions by line, by stop (TD-006) or both | `test_fr_inf_08_*` (8 tests: 1 unit, 7 integration) | PASS |
| FR-INF-09 (Should) | All seven reads are public; tokens, even expired or malformed, are ignored; contract declares no security | `test_fr_inf_09_token_on_public_read_ignored`, `test_fr_inf_09_consultation_operations_public_and_implemented`, `test_fr_inf_09_malformed_consultation_query_returns_400` | PASS |
| NFR-PRF-01 (Should) | Reads use their indexes at nominal volume; p95 of every read under 200 ms with 10 clients; unreachable or slow database answers 503, not a late 200 | `test_nfr_prf_01_consultation_queries_use_indexes`, `test_nfr_prf_01_consultation_reads_unavailable_return_503`, `test_nfr_prf_01_slow_consultation_query_returns_503`, `make test-performance` (6.4) | PASS; the load run as a CI gate is DEFERRED below |
| NFR-PRF-05 (Should) | The target is verified by automated tests: plan checks in CI, load script on demand, one nominal-volume generator | `test_nfr_prf_05_nominal_volume_seeded_once`, 6.3, 6.4 | PASS |
| NFR-DAT-03 (Must) | Lisbon day bounds on DST days, `24:35` past midnight, DST timetables unshifted, departures by stored UTC instants | `test_nfr_dat_03_*` (6 new tests: 1 unit, 5 integration; the existing timing tests still pass) | PASS |

## Deferred claims

| Claim | Why deferred | Follow-up |
|---|---|---|
| Departures of a diverted trip at its alternative stop (FR-INF-06, FR-INF-07) | Core stores no time at the alternative stop; listing the skipped stop's time would be wrong by the detour (TD-008). The trip is listed at its own stop, `not_served`, naming the alternative | FEAT-CORE-06, issue #53: staff enter travel times to and from the alternative stop, core computes a time there |
| Ticket validation at the alternative stop | Ticketing answers `STOP_OUTSIDE_TRIP` there today; ticketing's scope, not this change's (TD-008) | TKT-05, issue #37 |
| `make test-performance` as a CI gate (NFR-PRF-01) | Shared runners make timing unreliable; by design on demand (TD-009). CI gates the plan checks of 6.3 instead | Rerun on changes to these reads, their SQL or indexes (README); revisit if a stable runner becomes available |

Follow-ups posted by the team:

- #53, alternative-stop timing: https://github.com/RodrigoRLuis/MetroIsJustABus/issues/53#issuecomment-7500669538
  and https://github.com/RodrigoRLuis/MetroIsJustABus/issues/53#issuecomment-7517834926
- #37, `STOP_OUTSIDE_TRIP` at the alternative stop: https://github.com/RodrigoRLuis/MetroIsJustABus/issues/37#issuecomment-7500670039
- Web, timetable rows by `stop_id`: https://github.com/RodrigoRLuis/MetroIsJustABus/issues/104. Delivered by
  #121 (`71260e1`, merged into `main` and into this branch), which closed #104; no longer deferred. The web names
  each timetable row by its stop time's `stop_id` (`test_fr_inf_04_timetable_rows_named_by_stop_id`).

## Rework and defects found while applying

- **5.1, test defects.** `test_nfr_dat_03_departure_past_midnight` first seeded a trip whose *first*
  stop was at `24:35`. `seed_trip` uses that time as the template departure, and departures stop at
  `23:59`, so the insert failed a check constraint. Fixed in the test: the trip departs at `23:50` and
  reaches the stop at `24:35` as its second stop. `test_fr_inf_06_limit_and_from` expected 8
  departures after 09:00 where 15 departures from 08:05 leave 9. Fixed the expected list. No code
  changed for either.
- **6.2, generator defect.** The refusal check ran after `BEGIN`, so a refused second run left an
  aborted transaction open on an autocommit psycopg connection. Moved the check before `BEGIN`. With
  psql the outcome did not change: exit 3 on the second run.
- **7.1, inherited lint failure.** `ruff check` failed on `tests/test_contracts.py:118` (105
  characters), a line produced by this branch's merge commit `e62b533` combining the assertions of
  `main` and `feat/add-schedules-and-trips`. Wrapped, without a behaviour change.

## Findings for the team

- **Nominal seeding is slower than the design estimated:** 80 s in the integration suite and 85 s
  into compose, against the 20-40 s of the design's risk table. The days were not cut, because the
  plans must be checked at the volume NFR-PRF-01 names. If CI time becomes a problem, the design
  allows cutting days while the plans still pick the indexes, noted here.
- **Local `.env` drift:** a `.env` made before `RABBITMQ_DEFAULT_USER`, `RABBITMQ_MANAGEMENT_URL` and
  `TICKETING_PAYMENT_MODE` existed makes `make compose-up` fail interpolation. Not a repository
  defect (`.env.example` lists them), but worth a note to the team.
- **The nominal data carries no trip effects.** The generator writes disruptions and their scope,
  but not the `expected_at`, `not_served` and status changes that FEAT-CORE-06 will apply to trips.
  On the 7.1 stop screen, the departures therefore show the line's disruption badge, not a
  per-departure "not served". The queries do not branch on those columns, so the plans and timings
  should not change. Once CORE-06 exists, the generator can add the effects.
