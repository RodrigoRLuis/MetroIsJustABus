# Implementation Review

Evidence from 2026-12-10 on `feat/add-web-staff-audit-trail`, branched from `main` at `0caa01e` (after #141 and #150). The web commands ran in `web/` with Node.js 26.14.0 on Windows; CI uses Node.js 20.

`npm test` below is `npx vitest run`. Result: 22 files, 223 tests passed, 11 of them new in `web/src/staff/audit.test.tsx`.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| FR-HIS-03, FR-HIS-02: the screen reads the last seven Lisbon days (`from` `2026-12-01T00:00:00Z`, `until` `2026-12-08T00:00:00Z`, `limit` `50`) and lists entries newest first, each with its change, item name and link, actor and correlation id. The signed-in account's entry is marked "(you)", and the snapshot is shown in full. Load more sends the cursor with the same filters and disappears on the last page (`test_fr_his_03_staff_list_audit_trail_newest_first_with_paging`) | `npm test` | 0 | PASS |
| FR-HIS-03: item type, lower-cased item id, own account (Only my changes) and period are sent as query, from the first page (`test_fr_his_03_filters_sent_as_query`). Both dates empty read the whole trail (`test_fr_his_03_whole_trail_without_dates`) | `npm test` | 0 | PASS |
| FR-HIS-03: ids that are not UUIDs, a reversed period and a single date are named on screen and nothing is sent (`test_fr_his_03_audit_rules_checked_before_sending`) | `npm test` | 0 | PASS |
| NFR-SEC-06: an anonymised actor shows "Anonymised account", never null or empty, with its snapshot (`test_nfr_sec_06_anonymised_actor_shown_as_such`) | `npm test` | 0 | PASS |
| NFR-DAT-03: 2026-10-25 is sent as 25 hours (`2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z`) and 2026-03-29 as 23 hours (`2026-03-29T00:00:00Z` to `2026-03-29T23:00:00Z`) (`test_nfr_dat_03_audit_period_across_clock_change`) | `npm test` | 0 | PASS |
| FR-ACC-04, NFR-SEC-01: visitors and passengers get the access notice and send no audit read, and the staff menu lists Audit trail (`test_fr_acc_04_audit_trail_needs_staff_role`). A `401` ends the session (`test_nfr_sec_01_audit_401_expires_session`), and a `403` shows the access notice (`test_nfr_sec_01_audit_403_shows_access_notice`) | `npm test` | 0 | PASS |
| NFR-COM-05, NFR-AVL-03: a `503` after the read's retry shows the unavailable message with the correlation id, and Retry loads the trail (`test_nfr_com_05_audit_read_down_offers_retry`) | `npm test` | 0 | PASS |
| NFR-USA-04: the screen in Portuguese shows whole phrases that agree in gender ("Perturbação registada", "Horário publicado"), "(você)" and "Conta anonimizada" (`test_nfr_usa_04_audit_trail_in_portuguese`). `en` and `pt` have the same keys (`test_nfr_usa_04_language_switching`) | `npm test` | 0 | PASS |
| NFR-TST-09: the new tests detect broken logic. 9 mutations, all killed: the cursor dropped; an anonymised actor shown raw; UTC instead of Lisbon midnight; the item id not lower-cased; a wrong phrase for a published schedule; the id rule removed; every entry marked "(you)"; the whole trail refused; the page size dropped on apply. The last one survived the first run, so the filter test now checks `limit` | one replacement per mutation, then `npx vitest run src/staff/audit.test.tsx` | 1 per mutation (expected) | PASS |
| NFR-TST-05: type check and production build | `npm run lint`, `npm run build` | 0 | PASS |
| The change and every spec are valid | `openspec validate add-web-staff-audit-trail --strict`, `openspec validate --all --strict` (15 passed) | 0 | PASS |
| FR-HIS-03, NFR-USA-03: the screen against the real core on the local Compose stack, with the web image built from this branch, signed in as staff, at phone width. The first page holds 50 entries newest first, with Lisbon times and the right phrases and links ("Disruption resolved", "Schedule published"). Load more brings the 51st, and core's own read of the same period returns 51 with no next cursor. Filtering by Disruption and Only my changes sends `entity_type=disruption`, the signed-in `actor_account_id`, the period's UTC bounds and `limit=50`, and every entry shown is a disruption by "(you)". The snapshot opens, Portuguese shows "Perturbação resolvida", and axe finds no WCAG 2.1 A or AA violation, with the snapshot closed or open | a throwaway Playwright script against `http://localhost:8080` (not committed), and `GET /api/v1/admin/audit-entries?limit=500` with a staff token | 0 | PASS |

## AI-assisted rework

- The first draft built each change from an item word and an action word. That gives "Horário criada" in Portuguese, because "horário" is masculine. It now has one phrase per item and action the contract allows (TD-003).
- The page-size mutation survived the first run. The filter test now asserts `limit` on the filtered read.
- The first real-stack attempt found the backends stopped. It ran again once the stack was back up.
