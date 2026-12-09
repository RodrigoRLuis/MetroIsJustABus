# Tasks: Reinstated Trip Text

## 1. History sentence

- [x] 1.1 Pick the sentence for `core.trip.reinstated` from `event_type` in `web/src/notifications/NotificationsPage.tsx`, add `notify.change.trip.reinstatedCancelled` and correct `notify.change.trip.reinstated` in `en.ts` and `pt.ts`. Verify with `test_fr_not_06_reinstated_trip_text_by_event_type` in `web/src/notifications/history.test.tsx` and the key check in `test_nfr_usa_04_language_switching`. (Refs: FR-NOT-02, FR-NOT-06, NFR-MNT-02, NFR-USA-04, TD-001)

## 2. Verification and review evidence

- [x] 2.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`. Check with a mutation run that the new test detects the old single sentence and a swapped mapping. Run `openspec validate show-reinstated-trip-text --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 2.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #130 on `fix/show-reinstated-trip-text` with green CI and a teammate's approval.
- Archive `show-reinstated-trip-text` as the last commit of the implementation PR, once a human asks.
