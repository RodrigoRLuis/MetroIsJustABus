# Tasks: Label Timetable Rows by Stop ID

## 1. Schedule rows

- [x] 1.1 Add `stop_id` to the template stop time type, and the required `departure` to the template trip type, in `web/src/api/coreNetwork.ts` and to the timetable fixtures in `web/src/test/networkFixtures.ts` and `web/src/consultation/consultation.test.tsx`, as in `TemplateStopTime` of `contracts/openapi/core-v1.yaml`. (Refs: FR-INF-04, TD-001)
- [x] 1.2 Name each row of `TimetableView` (`web/src/consultation/LinePage.tsx`) by its template stop times' `stop_id`, ordered by `sequence`, and drop the line's `sequence -> stop_id` map. Verify with `test_fr_inf_04_timetable_rows_named_by_stop_id`, `test_fr_inf_04_timetable_stop_visited_twice` and `test_fr_inf_04_timetable_stop_names_unavailable` in `web/src/consultation/consultation.test.tsx`, and with the existing consultation tests. (Refs: FR-INF-04, FR-INF-05, TD-001)

## 2. Verification and review evidence

- [x] 2.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect rows named from the line read, and run `openspec validate label-timetable-rows-by-stop-id --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 2.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #104 on `feat/label-timetable-rows-by-stop-id` after #98 is merged, with green CI and a teammate's approval.
- Archive `label-timetable-rows-by-stop-id` as the last commit of the implementation PR, once a human asks.
