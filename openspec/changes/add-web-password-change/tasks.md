# Tasks: Change Password in the Web Application

## 1. Core accounts client

- [x] 1.1 Add `ChangePasswordInput` and `changeOwnPassword()` to `CoreAccountsClient` (`web/src/api/coreAccounts.ts`): `POST /api/v1/accounts/me/password` with the token, sent once with the 1 s timeout. Add `changePassword` to `AuthContext`, ending the session on `401`. Verify with `test_fr_acc_03_change_password_request_sent_once` in `web/src/api/coreAccounts.test.ts`. No contract change. (Refs: FR-ACC-03, NFR-SEC-01, NFR-COM-05, TD-002)

## 2. Change password section

- [x] 2.1 Add the Change password section to the signed-in Account screen (`web/src/pages/AccountPage.tsx`) with the three labelled fields and the rules of TD-001 checked before sending. Verify with `test_fr_acc_03_passenger_changes_password`, `test_fr_acc_02_staff_changes_password`, `test_nfr_sec_08_password_rules_checked_before_sending` and `test_fr_acc_03_signed_out_sees_no_password_form`. (Refs: FR-ACC-03, FR-ACC-02, NFR-SEC-08, NFR-USA-03, TD-001)
- [x] 2.2 Map the answers as in TD-002 and clear the fields after each one. Verify with `test_fr_acc_03_wrong_or_unchanged_password_clears_fields`, `test_nfr_com_05_password_change_unknown_outcome_not_resent` and `test_nfr_sec_01_password_change_401_ends_session`. (Refs: FR-ACC-03, NFR-SEC-01, NFR-COM-05, NFR-COM-06, TD-002)
- [x] 2.3 Add the `auth.password.*` texts in `en.ts` and `pt.ts`. Verify with `test_nfr_usa_04_password_change_in_portuguese`. (Refs: NFR-USA-04, TD-001, TD-002)

## 3. Verification and review evidence

- [ ] 3.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect broken rules, field clearing, retry and mapping logic, check the form against core on the local stack, and run `openspec validate add-web-password-change --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-09)
- [x] 3.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the draft pull request for issue #159 on `feat/add-web-password-change`, with green CI, a teammate's approval and the core owner's review of the contract use.
- Archive `add-web-password-change` as the last commit of the implementation PR, once a human asks.
