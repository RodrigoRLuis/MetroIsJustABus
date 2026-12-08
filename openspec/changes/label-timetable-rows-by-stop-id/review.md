# Implementation Review

Evidence from 2026-12-08 on `feat/label-timetable-rows-by-stop-id` with `main` at `5b1cae7` merged in, which includes #98. The branch was first built on #98's branch, because `TemplateStopTime.stop_id` comes from #98's change to `contracts/openapi/core-v1.yaml`. The web commands ran in `web/` with Node.js 26.14.0 on Windows. CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 16 files, 128 tests passed, 3 of them new in this change.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-INF-04: each schedule row is named by its template stop times' `stop_id`, in `sequence` order, with that stop's disruption highlight. A line read that disagrees with the timetable, or has no stop at a sequence, does not change the names, and no `#<sequence>` is shown (`test_fr_inf_04_timetable_rows_named_by_stop_id`) | `npm test` | 0 | PASS |
| FR-INF-04: a stop at two sequences gets two rows with their own times (`test_fr_inf_04_timetable_stop_visited_twice`) | `npm test` | 0 | PASS |
| FR-INF-04: when `GET /api/v1/stops` fails, the rows read "Stop name unavailable" and the times are still shown (`test_fr_inf_04_timetable_stop_names_unavailable`) | `npm test` | 0 | PASS |
| FR-INF-04, FR-INF-05: the existing schedule, trip and highlight tests still pass with contract-shaped fixtures (`stop_id` on each stop time, `departure` on each template trip) | `npm test` | 0 | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 3 mutations, all killed: rows named from the line read (`main`'s `LinePage.tsx`), rows not sorted by `sequence`, row highlight removed | one replacement per mutation, then `npx vitest run src/consultation/consultation.test.tsx` | 0 | PASS |
| Spec delta is valid | `openspec validate label-timetable-rows-by-stop-id --strict` | 0 | PASS |
| The web types match `TemplateTrip` and `TemplateStopTime` in `core-v1.yaml` on `main` (from #98): the types were compared with the contract by hand, and the type check confirms the fixtures and the screen use them | manual comparison of `contracts/openapi/core-v1.yaml` with `web/src/api/coreNetwork.ts`, then `npm run lint` | 0 | PASS |
| The schedule rows work against the deployed core | — | — | DEFERRED: core serves the timetable only after #105 is merged and deployed. Follow-up: verify on the deployed system in #62. |

## AI-assisted rework

- The issue said `stop_id` was already in the contract. On `main` it is not: #98 adds it. Rodrigo chose to build this branch on #98's branch. After #98 was squash-merged, `main` was merged in: the core conflicts took `main`'s side, and the leftover unarchived `add-schedules-and-trips` folder was removed. The checks above were rerun after that merge.
- #98's contract also makes `departure` required on `TemplateTrip`. The web type and fixtures gained it too, so the fixtures stay contract-shaped. The screen still orders trips by the first stop time.
- The first run of the three new tests timed out. The test helper awaited a query inside `waitFor`, and the schedule section and its table share the accessible name "Schedule". The helper now reads the rows synchronously from the table. No production code changed.
- Claude Code (Opus 5.5) drafted the artifacts, code and tests.
- The automated review of PR #121 asked to archive the change as the last commit, and Rodrigo asked for it. Its follow-ups were also applied:
  - the test helper finds the schedule by the `table` role, not by the CSS class `table-scroll`;
  - the "Stop names are unavailable in the schedule" scenario uses the existing spec's trigger, "fails with `503` twice";
  - the contract-match row cites the manual comparison and `npm run lint`.
  The tests, lint, build and the three mutations were rerun after these changes, with the same results. The branch keeps its `feat/` prefix while the commits use `fix(web)`, which the review accepted.
