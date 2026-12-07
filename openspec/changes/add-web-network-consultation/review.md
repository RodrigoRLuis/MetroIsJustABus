# Implementation Review

Evidence from 2026-12-07 on `feat/add-web-network-consultation`. The host has no Node.js, so the web commands ran in `node:22-alpine`. Web command used below:

`docker run --rm -v "<repo>/web:/app" -w /app node:22-alpine sh -c "npx vitest run --reporter=verbose"` (written `npm test` in the table). Result: 9 files, 41 tests passed, 18 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-INF-01, FR-INF-09: lines are listed without a session, and no consultation call sends `Authorization` (`test_fr_inf_01_lists_lines_without_sign_in`, `test_fr_inf_09_consultation_calls_send_no_token`) | `npm test` | 0 | PASS |
| FR-INF-02: a line's stops are shown in `sequence` order from an unordered response; an unknown line shows "does not exist" without retry (`test_fr_inf_02_line_shows_ordered_stop_sequence`, `test_fr_inf_02_unknown_line_shows_not_found`) | `npm test` | 0 | PASS |
| FR-INF-03: stop search sends the trimmed `name`, a stop lists the lines in its `line_ids`, and a malformed id (`400 VALIDATION_ERROR`) shows "does not exist" (`test_fr_inf_03_search_stops_and_lines_serving_stop`, `test_fr_inf_03_malformed_stop_id_shows_not_found`) | `npm test` | 0 | PASS |
| FR-INF-04: the schedule loads for today's Lisbon date from the injected clock and reloads, with the trips, for a picked date; notices are shown (`test_fr_inf_04_timetable_for_selected_date`) | `npm test` | 0 | PASS |
| FR-INF-05: a trip shows scheduled and expected time per stop and its largest delay; the day's trips follow `next_cursor`, keep the newer snapshot and are ordered by departure (`test_fr_inf_05_trip_expected_time_at_each_stop`, `test_fr_inf_05_trips_for_day_follow_cursor_and_order_by_departure`) | `npm test` | 0 | PASS |
| FR-INF-06: next departures request `limit=10`, show line code, expected time, the scheduled time beside a late one and cancelled departures, and refresh on demand (`test_fr_inf_06_next_departures_at_stop`) | `npm test` | 0 | PASS |
| FR-INF-07: cancelled trips show no expected times; diverted trips mark the stop not served with its alternative (`test_fr_inf_07_cancelled_and_diverted_trips_shown`, `test_fr_inf_07_cancelled_trip_has_no_expected_times`) | `npm test` | 0 | PASS |
| FR-INF-08: disruptions are filtered by `line_id`, `stop_id` and both, and resolved ones are not listed (`test_fr_inf_08_disruptions_filtered_by_line_and_stop`) | `npm test` | 0 | PASS |
| NFR-USA-02: affected lines, stops and trips carry a text badge naming the disruption types; unaffected ones carry none (`test_nfr_usa_02_affected_lines_stops_and_trips_highlighted`) | `npm test` | 0 | PASS |
| NFR-DAT-03: `24:35` and a 23:35Z stop on service day 2026-10-24 show `00:35` next day; times either side of the October and March clock changes and Lisbon dates near midnight UTC are correct (`test_nfr_dat_03_trip_past_midnight_shows_next_day`, `test_nfr_dat_03_lisbon_times_across_dst_change`) | `npm test` | 0 | PASS |
| NFR-COM-05, NFR-AVL-03, NFR-TST-06: when core answers `503`, the client retries once, then the screen shows the message with `correlation_id`, and Retry loads the data; a failed disruption read leaves lines and stops usable with a notice (`test_nfr_com_05_core_unavailable_shows_retry_with_correlation_id`, `test_fr_inf_07_disruptions_unavailable_keeps_consultation_working`) | `npm test` | 0 | PASS |
| NFR-USA-04: `en` and `pt` have the same keys, including the new ones (`test_nfr_usa_04_language_switching`) | `npm test` | 0 | PASS |
| NFR-TST-05: typecheck and production build pass | `docker run ... node:22-alpine sh -c "npm run lint && npm run build"` | 0 | PASS |
| NFR-TST-09: the tests detect broken logic. With `affecting()` always returning no disruptions and `lisbonClockTime` forced to UTC, 3 tests failed (`test_nfr_usa_02_...`, both `test_nfr_dat_03_...`); both mutations were then reverted and the suite passed again | `docker run ... node:22-alpine sh -c "npx vitest run src/consultation src/format"` on the mutated files | 1 (expected) | PASS |
| NFR-TST-09: OpenSpec strict validation passes for the change and the repository | `openspec validate add-web-network-consultation --strict`; `openspec validate --all --strict` | 0 | PASS |
| Live consultation against the running core: `listLines`, `getLine`, `getLineTimetable`, `listStops`, `getStop`, `listStopDepartures` and `listDisruptions` are `x-implemented: false` in `core-v1.yaml`, so the screens were verified with fetch doubles built from the contract schemas and examples. Follow-up: FEAT-CORE-05 (#52) implements them; the end-to-end check on the deployed system is #62 | N/A | N/A | DEFERRED |
| WCAG 2.1 AA audit of the new screens (NFR-USA-03): labelled fields, keyboard-scrollable tables, text badges and AA colour pairs are in place, but no audit was run. Follow-up: #62 | N/A | N/A | DEFERRED |

## AI-assisted work and rework

- Claude Code (Claude Opus 5.5) wrote the planning artifacts, code and tests on request of the issue owner.
- The first `openspec validate --strict` failed: the requirement "Disruptions consulted and highlighted" was over 500 characters. It was split into "Disruptions consulted by line or stop" and "Disruptions highlighted where they apply".
- The `VALIDATION_ERROR` scenario had no test at first; `test_fr_inf_03_malformed_stop_id_shows_not_found` was added.
- The mutation check above verified that the tests are not vacuous, since all tests passed on their first run.
