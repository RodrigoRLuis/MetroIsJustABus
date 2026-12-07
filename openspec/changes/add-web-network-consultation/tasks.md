# Tasks: Passenger Web App Network and Disruption Consultation Screens

## 1. Consultation API client

- [x] 1.1 Add `CoreNetworkClient` (`web/src/api/coreNetwork.ts`) with the schema types and one method per consultation operation of `contracts/openapi/core-v1.yaml`, sending no token, plus `listTripsForDay` following `next_cursor` and keeping the newer snapshot of a repeated trip. Add `useResource` (`web/src/api/useResource.ts`). Verify with `test_fr_inf_09_consultation_calls_send_no_token` and `test_fr_inf_05_trips_for_day_follow_cursor_and_order_by_departure` in `web/src/api/coreNetwork.test.ts`. (Refs: FR-INF-01, FR-INF-05, FR-INF-09, NFR-COM-05, TD-001)

## 2. Lisbon time formatting

- [x] 2.1 Add `web/src/format/time.ts` (`lisbonClockTime`, `scheduleClockTime`, `lisbonDate`, `formatLisbonDateTime`). Verify with `test_nfr_dat_03_trip_past_midnight_shows_next_day` and `test_nfr_dat_03_lisbon_times_across_dst_change` in `web/src/format/time.test.ts`. (Refs: NFR-DAT-03, TD-004)

## 3. Screens, routes and translations

- [x] 3.1 Add `matchRoute` and nested active links to `web/src/router.tsx`, the `ConsultationProvider`, the disruption badge and error notice (`web/src/consultation/shared.tsx`), the routes and "Disruptions" link in `web/src/App.tsx`, `en`/`pt` keys and styles. Verify `npm run lint` and `test_nfr_usa_04_language_switching`. (Refs: NFR-USA-01, NFR-USA-04, TD-005)
- [x] 3.2 Implement `/lines` (`LinesPage`) and `/stops/:stopId` (`StopPage`). Verify with `test_fr_inf_01_lists_lines_without_sign_in`, `test_fr_inf_03_search_stops_and_lines_serving_stop`, `test_fr_inf_03_malformed_stop_id_shows_not_found` and `test_fr_inf_06_next_departures_at_stop`. (Refs: FR-INF-01, FR-INF-03, FR-INF-06, FR-INF-09)
- [x] 3.3 Implement `/lines/:lineId` (`LinePage`) and `/trips/:tripId` (`TripPage`). Verify with `test_fr_inf_02_line_shows_ordered_stop_sequence`, `test_fr_inf_02_unknown_line_shows_not_found`, `test_fr_inf_04_timetable_for_selected_date`, `test_fr_inf_05_trip_expected_time_at_each_stop`, `test_fr_inf_07_cancelled_and_diverted_trips_shown` and `test_fr_inf_07_cancelled_trip_has_no_expected_times`. (Refs: FR-INF-02, FR-INF-04, FR-INF-05, FR-INF-07, NFR-DAT-03, TD-002)
- [x] 3.4 Implement `/disruptions` (`DisruptionsPage`) and disruption highlighting on every screen. Verify with `test_fr_inf_08_disruptions_filtered_by_line_and_stop` and `test_nfr_usa_02_affected_lines_stops_and_trips_highlighted`. (Refs: FR-INF-07, FR-INF-08, NFR-USA-02, TD-003)

## 4. Failure handling

- [x] 4.1 Show the translated error with `correlation_id` and a retry action when a read fails, and keep screens working when only the disruption read fails. Verify with `test_nfr_com_05_core_unavailable_shows_retry_with_correlation_id` and `test_fr_inf_07_disruptions_unavailable_keeps_consultation_working`. (Refs: NFR-AVL-03, NFR-COM-05, NFR-TST-06, TD-001, TD-003)

## 5. Verification and review evidence

- [x] 5.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check that the tests detect broken highlighting and time-zone logic (mutation check), and run `openspec validate add-web-network-consultation --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 5.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## 6. Review fixes (PR #87)

- [x] 6.1 Show the stops-list, lines-list and filter-list failures with a retry, tell "loading" and "failed" apart from "no longer in service", and add the missing disruption badges on trip and schedule stop rows, the trip's line link and departures. Verify with `test_nfr_avl_03_stop_names_unavailable_shows_retry`, `test_fr_inf_08_filter_lists_unavailable_show_retry`, `test_nfr_usa_02_trip_stops_line_and_schedule_highlighted` and `test_nfr_usa_02_departures_highlight_affected_lines`. (Refs: NFR-AVL-03, NFR-USA-02, FR-INF-07, TD-001, TD-003)
- [x] 6.2 Label and order trips by scheduled departure, show expected times only for trips that run, order the timetable columns by departure, show only current notices with a label for every status, and say when trips for a scheduled date are not generated yet. Verify with `test_fr_inf_05_trip_list_shows_scheduled_departure_and_no_expected_for_cancelled`, `test_fr_inf_04_schedule_orders_trips_and_shows_only_current_notices` and `test_fr_inf_05_trips_not_generated_yet_for_scheduled_date`. (Refs: FR-INF-04, FR-INF-05, FR-INF-07, TD-002, TD-003)
- [x] 6.3 Treat and retry `502`/`504` as unavailable, compare instants parsed, and keep "does not exist" for `VALIDATION_ERROR` on the screen's own line, stop or trip only. Verify with `test_nfr_com_05_gateway_error_is_retried_once`, `test_nfr_com_05_gateway_error_shows_unavailable_with_retry`, `test_nfr_com_05_core_timeout_shows_unavailable_with_retry`, `test_fr_inf_05_trips_for_day_compare_updated_at_as_instants` and `test_fr_inf_04_rejected_date_is_not_reported_as_missing_line`. (Refs: NFR-COM-05, NFR-AVL-03, FR-INF-05, TD-001)
- [x] 6.4 Mark a section link on its detail pages with `aria-current="true"` instead of `"page"`, covering `/stops/:stopId` and `/trips/:tripId`. Verify with `test_nfr_usa_01_section_link_marks_detail_pages_as_location`. (Refs: NFR-USA-01, TD-005)
- [x] 6.5 Add a failure scenario to the schedule, departures and disruptions requirements, with `test_fr_inf_04_schedule_unavailable_keeps_line_shown`, `test_fr_inf_06_departures_unavailable_keeps_stop_shown` and `test_fr_inf_08_disruptions_unavailable_shows_retry`. Rerun lint, tests, build, the mutation check and `openspec validate --strict`, and update `review.md`. (Refs: NFR-TST-01, NFR-TST-06, NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #58 on `feat/add-web-network-consultation`, with green CI and a teammate's approval.
- Archive `add-web-network-consultation` as the last commit of the implementation PR, once a human asks.
