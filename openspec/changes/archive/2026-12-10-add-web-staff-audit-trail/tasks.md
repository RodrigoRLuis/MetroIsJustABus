# Tasks: Staff Audit Trail Screen

## 1. Client and screen

- [x] 1.1 Add the `AuditEntry` and `AuditFilter` types and `listAuditEntries` to `web/src/api/coreAdmin.ts`, following `listAuditEntries` and `audit-entry-v1.schema.json`. (Refs: FR-HIS-03, TD-001)
- [x] 1.2 Add `web/src/staff/AuditPage.tsx`:
  - filters: the period, item type, item id and account, with Only my changes;
  - the paged list, with an item name from the snapshot, links to disruptions and schedules, the actor or "Anonymised account", and the folded snapshot;
  - checks of ids and the period before sending.

  Add the `/staff/audit` route and menu entry, the `en` and `pt` texts (one phrase per item and action) and the snapshot style. Verify with `test_fr_his_03_staff_list_audit_trail_newest_first_with_paging`, `test_fr_his_03_filters_sent_as_query`, `test_fr_his_02_whole_trail_without_dates`, `test_fr_his_03_type_outside_contract_shows_raw_type`, `test_fr_his_03_audit_rules_checked_before_sending`, `test_nfr_sec_06_anonymised_actor_shown_as_such`, `test_nfr_dat_03_audit_period_across_clock_change` and `test_nfr_usa_04_audit_trail_in_portuguese` in `web/src/staff/audit.test.tsx`. (Refs: FR-HIS-03, FR-HIS-02, NFR-SEC-06, NFR-DAT-03, NFR-USA-04, TD-001, TD-002, TD-003, TD-004, TD-005)

## 2. Access and failures

- [x] 2.1 Serve the audit read in the staff fetch double (`web/src/test/opsFixtures.ts`), with two pages, an own entry, a colleague's entry and an anonymised one. Verify access and failures with `test_fr_acc_04_audit_trail_needs_staff_role`, `test_nfr_sec_01_audit_401_expires_session`, `test_nfr_sec_01_audit_403_shows_access_notice`, `test_nfr_com_05_audit_read_down_offers_retry` and `test_nfr_avl_03_failed_load_more_keeps_entries`. (Refs: FR-ACC-04, NFR-SEC-01, NFR-COM-05, NFR-AVL-03, TD-006)

## 3. Verification and review evidence

- [x] 3.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`. Check with mutation runs that the new tests detect broken logic. Run `openspec validate add-web-staff-audit-trail --strict` and `openspec validate --all --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 3.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #145 on `feat/add-web-staff-audit-trail` with green CI and a teammate's approval.
- Archive `add-web-staff-audit-trail` as the last commit of the implementation PR, once a human asks.
