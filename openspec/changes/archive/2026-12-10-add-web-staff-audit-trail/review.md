# Implementation Review

Evidence from 2026-12-10 on `feat/add-web-staff-audit-trail`, branched from `main` at `0caa01e` (after #141 and #150) and updated to `410ebcb` (#155). The rows were refreshed after Daniel's review of PR #161. The web commands ran in `web/` with Node.js 26.14.0 on Windows; CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 22 files, 225 tests passed, 13 of them new in `web/src/staff/audit.test.tsx`.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-HIS-03, FR-HIS-02: the screen reads the last seven Lisbon days (`from` `2026-12-01T00:00:00Z`, `until` `2026-12-08T00:00:00Z`, `limit` `50`) and lists entries newest first, each with its change, item name and link, actor and correlation id. The signed-in account's entry is marked "(you)", and the snapshot is shown in full. Load more sends the cursor with the same filters and disappears on the last page (`test_fr_his_03_staff_list_audit_trail_newest_first_with_paging`) | `npm test` | 0 | PASS |
| FR-HIS-03, FR-HIS-02: item type, lower-cased item id, own account (Only my changes) and a chosen period are sent as query, from the first page (`test_fr_his_03_filters_sent_as_query`). Both dates empty read the whole trail (`test_fr_his_02_whole_trail_without_dates`) | `npm test` | 0 | PASS |
| FR-HIS-03, TD-003: an item type outside the contract (`account`, which #156 adds) shows "account (created)" and its id, and an unknown action on a known type shows "Line (merged)", never "undefined" (`test_fr_his_03_type_outside_contract_shows_raw_type`) | `npm test` | 0 | PASS |
| NFR-AVL-03, TD-006: a failed Load more shows the error with its correlation id and keeps the entries shown. Retry asks for the same cursor and appends the page (`test_nfr_avl_03_failed_load_more_keeps_entries`) | `npm test` | 0 | PASS |
| FR-HIS-03: ids that are not UUIDs, a reversed period and a single date are named on screen and nothing is sent (`test_fr_his_03_audit_rules_checked_before_sending`) | `npm test` | 0 | PASS |
| NFR-SEC-06: an anonymised actor shows "Anonymised account", never null or empty, with its snapshot (`test_nfr_sec_06_anonymised_actor_shown_as_such`) | `npm test` | 0 | PASS |
| NFR-DAT-03: 2026-10-25 is sent as 25 hours (`2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z`) and 2026-03-29 as 23 hours (`2026-03-29T00:00:00Z` to `2026-03-29T23:00:00Z`) (`test_nfr_dat_03_audit_period_across_clock_change`) | `npm test` | 0 | PASS |
| FR-ACC-04, NFR-SEC-01: visitors and passengers get the access notice and send no audit read, and the staff menu lists Audit trail (`test_fr_acc_04_audit_trail_needs_staff_role`). A `401` ends the session (`test_nfr_sec_01_audit_401_expires_session`), and a `403` shows the access notice (`test_nfr_sec_01_audit_403_shows_access_notice`) | `npm test` | 0 | PASS |
| NFR-COM-05, NFR-AVL-03: a `503` after the read's retry shows the unavailable message with the correlation id, and Retry loads the trail (`test_nfr_com_05_audit_read_down_offers_retry`) | `npm test` | 0 | PASS |
| NFR-USA-04: the screen in Portuguese shows whole phrases that agree in gender ("Perturbação registada", "Horário publicado"), "(você)" and "Conta anonimizada" (`test_nfr_usa_04_audit_trail_in_portuguese`). `en` and `pt` have the same keys (`test_nfr_usa_04_language_switching`) | `npm test` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 11 mutations, all killed: the cursor dropped; an anonymised actor shown raw; UTC instead of Lisbon midnight; the item id not lower-cased; a wrong phrase for a published schedule; the id rule removed; every entry marked "(you)"; the whole trail refused; the page size dropped on apply; the raw-type fallback removed; the item-id fallback of the summary line removed. The page-size one survived the first run, so the filter test now checks `limit`. The item-id one survived until the third review, so the test now reads the summary line itself | one replacement per mutation, then `npx vitest run src/staff/audit.test.tsx` | 1 per mutation (expected) | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| The change and every spec are valid | `openspec validate add-web-staff-audit-trail --strict`, `openspec validate --all --strict` (15 passed) | 0 | PASS |
| FR-HIS-03, NFR-USA-03: the screen against the real core on the local Compose stack, with the web image built from this branch at the review fixes, at Pixel 7 size in Chromium. Steps and results in [Real-stack check](#real-stack-check) below. | a Playwright script against `http://localhost:8080` running the steps listed, kept outside the repository because the e2e suite (#160) is not on `main` yet | 0 | PASS |

## Real-stack check

Steps:

1. Sign in through the Account page as the local staff account.
2. Open Staff, then Audit trail in "Staff sections".
3. Read the list.
4. Press Load more.
5. Run axe with the WCAG 2.0/2.1 A and AA tags.
6. Choose item type Disruption, press Only my changes, then Show changes.
7. Open the first Saved result and run axe again.
8. Switch to PT.

Results:

- The first read sent `from=2026-12-04T00:00:00Z`, `until=2026-12-11T00:00:00Z` and `limit=50`. It showed 50 entries newest first ("Disruption resolved", "Disruption registered", "Schedule published").
- Load more sent the cursor and showed 100 of the 103 entries core returns for the same period (`GET /api/v1/admin/audit-entries?limit=500&from=2026-12-04T00:00:00Z`, staff token).
- The filter sent `entity_type=disruption` and the signed-in account's `actor_account_id`. All 13 entries shown are disruptions marked "(you)".
- The snapshot opened as JSON.
- axe found 0 violations with the snapshot closed and open.
- PT shows "Perturbação resolvida".

Follow-up: add these steps as an audit journey to `web/e2e/journeys/staff.spec.ts` once #160 is merged.

## AI-assisted rework

- The first draft built each change from an item word and an action word. That gives "Horário criada" in Portuguese, because "horário" is masculine. It now has one phrase per item and action the contract allows (TD-003).
- The page-size mutation survived the first run. The filter test now asserts `limit` on the filtered read.
- The first real-stack attempt found the backends stopped. It ran again once the stack was back up.
- **Daniel's review of PR #161:**
  - The real-stack row now lists its steps, and they were run again at the review fixes.
  - The whole-trail test carries FR-HIS-02, since the screen consults the trail over any period.
  - An item type outside the contract shows the raw type, with a test, ahead of #156 adding `account`.
  - TD-002 and TD-006 name their alternatives, and NFR-USA-03 is in the proposal and the spec.
  - `UUID` moved to `web/src/staff/rules.ts`.
  - A failed Load more has its own test.
- In one full run during the fixes, `test_fr_dis_01_staff_register_line_cancellation_after_preview` in `operations.test.tsx` failed once. It passed in three runs of that file and in two full runs, and it is not touched by this change.
- **Third review of PR #161:** the reviewer's own mutation (summary line without its item-id fallback) survived, because the test only checked that the entry contained the id, which the "Item id" line always shows. The test now checks the summary line. The real-stack row's verdict is a bare PASS, with its steps moved to a list below the table, and task 2.1 got its missing comma.
