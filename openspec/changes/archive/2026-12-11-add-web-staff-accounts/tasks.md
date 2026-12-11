# Tasks: Staff Accounts Screen

## 1. Core admin client

- [x] 1.1 Add `listStaffAccounts` (`GET /api/v1/admin/accounts?role=staff`, staff read profile) and `createStaffAccount` (`POST /api/v1/admin/accounts`, staff token, 10 s, sent once) to `CoreAdminClient` in `web/src/api/coreAdmin.ts`, typed with the core contract's `Account`. No contract change. Verify with `test_fr_acc_04_staff_account_client_calls` and `test_nfr_com_05_staff_account_creation_sent_once_with_10_s_timeout` in `web/src/api/coreAdmin.test.ts`. (Refs: FR-ACC-04, NFR-COM-05, TD-003)

## 2. Rules and write kind

- [x] 2.1 Add `staffAccountBody` to `web/src/staff/rules.ts`: trimmed email matching core's pattern and at most 320 code points, trimmed display name of 1 to 100 code points, password of 12 to 200 code points sent as typed, and both passwords equal. Verify with `test_fr_acc_02_staff_account_rules_match_core` in `web/src/staff/rules.test.ts`. (Refs: FR-ACC-02, NFR-SEC-06, TD-002)
- [x] 2.2 Add the `unique-create` write kind to `web/src/staff/shared.tsx`: an unconfirmed answer reloads, offers Send again and shows its own message. Verify with `test_nfr_com_06_unconfirmed_staff_account_creation_offers_send_again`. (Refs: NFR-COM-06, TD-003)
- [x] 2.3 When **Send again** of a `unique-create` answers `409 EMAIL_ALREADY_REGISTERED`, reload the list and show `staff.error.emailTakenAfterResend` (the earlier attempt created the account if it is listed) instead of "use another email", keeping the input. Verify with `test_nfr_com_06_unconfirmed_staff_account_creation_offers_send_again`. (Refs: NFR-COM-06, TD-003; review of PR #181)

## 3. Screen

- [x] 3.1 Add `StaffAccountsPage` (`web/src/staff/StaffAccountsPage.tsx`) and its menu entry and route in `StaffArea`: the list with email, display name and Lisbon creation date, and the creation form. Verify with `test_fr_acc_04_staff_list_staff_accounts`, `test_fr_acc_04_staff_create_staff_account` and `test_nfr_com_05_staff_account_list_unavailable_keeps_form`. (Refs: FR-ACC-04, NFR-COM-05, TD-001)
- [x] 3.2 Map the creation's answers: `409 EMAIL_ALREADY_REGISTERED` and `400` keep the input, `201` clears the form and never shows the password, a broken rule sends nothing. Verify with `test_fr_acc_04_taken_email_keeps_input`, `test_fr_acc_02_broken_rules_send_nothing` and `test_nfr_sec_06_password_not_shown_after_creation`. (Refs: FR-ACC-04, FR-ACC-02, NFR-SEC-06, TD-002, TD-004)
- [x] 3.3 Keep passengers and visitors out: no menu entry, the access notice, and no request to `/api/v1/admin/accounts`. A `401` ends the session, a `403` shows the notice. Verify with `test_fr_acc_04_staff_accounts_need_staff_role` and `test_nfr_sec_01_staff_account_creation_401_and_403`. (Refs: FR-ACC-04, NFR-SEC-01, TD-001)
- [x] 3.4 Add the `staff.accounts.*` texts and menu entry in `en.ts` and `pt.ts`. Verify with `test_nfr_usa_04_staff_accounts_in_portuguese` and the type check of `pt.ts` against `en.ts`. (Refs: NFR-USA-04)
- [x] 3.5 Open `/staff/accounts` in `test_nfr_usa_03_staff_screens_pass_axe` (`web/e2e/journeys/accessibility.spec.ts`), reading only: the journeys create no staff account, because one cannot be deleted. Verify with the type check of `e2e/`. The axe run itself is deferred to CI in `review.md`. (Refs: FR-ACC-04, NFR-USA-03, TD-001)

## 4. Verification and review evidence

- [x] 4.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`. Check with a mutation run that the new tests detect broken rules, mapping, resend and password handling. Run `openspec validate add-web-staff-accounts --strict`. (Refs: NFR-TST-05, NFR-TST-07, NFR-TST-09)
- [x] 4.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the draft pull request for issue #157 on `feat/add-web-staff-accounts`, with green CI and a teammate's approval.
- Archive `add-web-staff-accounts` as the last commit of the implementation PR, once a human asks.
