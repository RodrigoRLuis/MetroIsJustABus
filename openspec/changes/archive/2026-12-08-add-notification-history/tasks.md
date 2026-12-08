# Tasks

Assumptions recorded while planning (confirm in review):

- `adopt-in-app-notifications` (#80, ADR-007) and `add-subscriptions-and-preferences` (#81) merge before this
  change. This branch starts from #81's branch and is rebased onto `main` once #81 is squash-merged.
  Changed while applying: #80 merged, and `main` and #81's later commits reach this branch through merges,
  never a rebase, so the published history stays.
- No application code writes notifications until #44. Tests insert rows with SQL through the application role,
  which is the role #44 will use.
- Integration tests use the existing harness: a real PostgreSQL 17 through `TEST_POSTGRES_URL` and
  `database_factory` for a fresh migrated database per test, reached with the application role.

## 1. Shared request helpers

- [x] 1.1 Move `RequestInvalid`, `parse_uuid`, `database_url` and `utc` from `notification/subscriptions/` into
  `notification/api_support.py` and import them from there, without changing behaviour. Verify: `python -m
  pytest -q notification/tests` passes unchanged and `python -m ruff check notification` exits 0.
  (Refs: NFR-MNT-02, TD-009)

## 2. Data

- [x] 2.1 Add `notification/migrations/004_notifications.sql` and `004_notifications.rollback.sql` with the table,
  constraints, index and `REVOKE UPDATE` of design.md (Data), and add `notifications` to
  `EXPECTED_TABLES["notification"]` in `tests/integration/test_migrations.py`. Verify: the integration suite
  passes the existing `test_nfr_dep_08_*` and `test_nfr_arc_04_*` cases for notification, plus
  `notification/tests/integration/test_notifications_schema.py` with
  `test_fr_not_03_database_rejects_second_notification_for_same_event`,
  `test_fr_his_01_application_role_cannot_update_notifications`,
  `test_fr_his_01_application_role_can_insert_read_and_delete_notifications`,
  `test_fr_not_06_database_rejects_unknown_event_or_change_type` and
  `test_nfr_dep_08_previous_release_tables_unchanged_by_004`. (Refs: FR-NOT-03, FR-HIS-01, NFR-DEP-08,
  NFR-DAT-01, TD-001, TD-004, TD-005, TD-006)

## 3. Contract

- [x] 3.1 Add `listNotifications` and `getNotification` to `contracts/openapi/notification-v1.yaml` with the
  `limit` and `cursor` parameters, `Notification` (snapshot tied to `change_type` by `$ref` to core's five data
  schemas) and `NotificationPage`, `bearerAuth` with `[passenger]`, the error responses (`VALIDATION_ERROR`,
  `AUTHENTICATION_REQUIRED`, `FORBIDDEN`, `NOTIFICATION_NOT_FOUND`, `DEPENDENCY_UNAVAILABLE`), and examples
  for a trip delay (a trip running past midnight) and a disruption diversion; list the operations in
  `contracts/README.md`. Verify: `python -m pytest -q tests/test_contracts.py` passes, including the existing
  `test_nfr_sec_01_notification_endpoints_require_passenger_token` and
  `test_nfr_com_03_notification_errors_use_shared_shape` over the new operations, and the new
  `test_nfr_com_03_notification_example_snapshots_match_core_schemas`. (Refs: NFR-COM-03, FR-NOT-06,
  NFR-SEC-01, NFR-TST-04, TD-003, TD-009)

## 4. Notification history

- [x] 4.1 Add `notification/notifications/repository.py` and `service.py` per TD-002, TD-003, TD-007 and TD-008
  (keyset page of `limit + 1` rows, newest first, read by id and account, cursor encode and strict decode,
  response shape with `Z` instants). Verify: `notification/tests/test_notification_service.py` passes with
  `test_fr_not_06_next_cursor_only_when_more_notifications_remain`,
  `test_fr_not_06_cursor_round_trip_keeps_position`,
  `test_fr_not_06_cursor_not_issued_by_notification_is_invalid`,
  `test_fr_not_06_missing_or_foreign_notification_raises_not_found` and
  `test_nfr_dat_03_instants_returned_in_utc_with_z`. (Refs: FR-NOT-06, NFR-SEC-08, NFR-DAT-03, TD-002,
  TD-003, TD-007, TD-008)
- [x] 4.2 Add `notification/notifications/api.py` and register it in `create_app`. Both routes check the token
  first, then validate `limit`, `cursor` and the id, then open the database. Verify:
  `notification/tests/test_notification_api.py` passes without a database, with
  `test_nfr_sec_01_every_notification_route_requires_passenger_token` (401 without a token and 403 for staff,
  with an unreachable database to prove that no data is touched),
  `test_fr_not_06_malformed_limit_cursor_or_id_returns_400` and
  `test_nfr_com_05_notification_history_database_unavailable_returns_503`, and the existing
  `test_nfr_com_03_implemented_routes_match_contract` covers the new routes. (Refs: FR-NOT-06, NFR-SEC-01,
  NFR-SEC-08, NFR-COM-05, NFR-COM-03, TD-007, TD-009)
- [x] 4.3 Add acceptance tests against a real migrated database in
  `notification/tests/integration/test_notification_endpoints.py`. Verify: the integration suite passes
  `test_fr_not_06_list_returns_only_own_notifications_newest_first`,
  `test_fr_not_06_paging_returns_every_notification_once` (45 notifications in pages of 20, 20 and 5),
  `test_fr_not_06_notification_delivered_while_paging_is_not_repeated`, `test_fr_not_06_empty_history`,
  `test_fr_not_06_read_one_notification_with_delivered_at`,
  `test_nfr_sec_01_other_passengers_notification_returns_404`,
  `test_fr_his_01_later_change_keeps_earlier_notification`,
  `test_nfr_dat_03_notifications_across_dst_change_ordered_by_instant`,
  `test_nfr_dat_03_trip_past_midnight_snapshot_unchanged` and
  `test_nfr_com_03_notification_endpoints_match_contract` (every status of both operations validates against
  `notification-v1.yaml`). (Refs: FR-NOT-06, FR-HIS-01, NFR-SEC-01, NFR-DAT-03, NFR-COM-03, NFR-TST-04,
  TD-003, TD-004, TD-007, TD-008)
- [x] 4.4 Update `docs/notification.md`: both endpoints and their error codes, the notification fields and the
  16 change types, paging, and the lifecycle and retention of `notifications`. Verify: both operations of
  `notification-v1.yaml` and the `notifications` table are named in the document (`grep`). (Refs: NFR-DAT-01,
  NFR-MNT-03, TD-003, TD-006)

## 5. Integration checks

- [x] 5.1 Run the full validation as CI does, plus a compose smoke check. Verify: `python -m ruff check shared
  core ticketing notification tests testsupport conftest.py infra`, `python -m pytest -m "not integration"`,
  the integration suite against a real PostgreSQL 17, `openspec validate --all --strict` and `docker compose
  --env-file .env.example config` all exit 0; with the compose topology up, `notification-migrate` exits 0
  with `004` applied, `GET :8002/api/v1/notifications` answers `401` without a token, `200` with an empty
  history for a valid passenger token, and returns a row inserted through the application role.
  (Refs: NFR-CI-01, NFR-TST-02, NFR-DEP-08, FR-NOT-06)
- [x] 5.2 Write `openspec/changes/add-notification-history/review.md`: one entry per claim with the command,
  exit code and a PASS or DEFERRED verdict. Mark DEFERRED, with follow-ups: the end-to-end check from a core
  change to the passenger's list (#44, after #42 and #43), deletion on `core.account.deleted` (#42), a token
  from core's login (#49), and the merge of #80 and #81. Verify: `openspec validate add-notification-history
  --strict` exits 0. Closed later: the token claim by 6.2, and the merges of #80 and #81 by the updates in
  `review.md`. (Refs: NFR-MNT-01, NFR-TST-09)

## 6. Core's token verification (#83)

- [x] 6.1 Merge #81's branch, which adopted core's `platform_common/auth.py` after #83 merged. Resolve the import
  conflict in `notification/tests/test_subscription_api.py` by keeping both the moved helpers and `NOW_AT`. Move
  `listNotifications` and `getNotification` to `require_auth("passenger")` and `g.principal.account_id`, and the
  history tests' clocks to `NOW_AT`. Verify: `notification/tests/test_notification_api.py` and
  `notification/tests/integration/test_notification_endpoints.py` pass, and `shared/platform_common/auth.py`
  and `runtime.py` equal `main`. (Refs: NFR-SEC-01, FR-NOT-06)
- [x] 6.2 Check end to end with compose that a token from core's `POST /api/v1/sessions` reads the history.
  Verify: `GET /api/v1/notifications` answers `200`, an unknown id `404` and no token `401`, and no token or
  password appears in the logs. (Refs: NFR-SEC-01, FR-NOT-06, FR-HIS-01)
- [x] 6.3 Update `design.md` and `review.md` and rerun the full validation. Verify: `python -m ruff check shared
  core ticketing notification tests testsupport conftest.py infra`, `CI=true python -m pytest --cov=shared
  --cov=core --cov=ticketing --cov=notification`, `openspec validate --all --strict` and
  `docker compose --env-file .env.example config` exit 0. (Refs: NFR-MNT-01, NFR-TST-09)

## 7. The core owner's review

- [x] 7.1 Store the core event's `event_version` with each notification per TD-010: the column
  `event_version SMALLINT NOT NULL` with `CHECK (event_version >= 1)` in `004_notifications`, a required
  `event_version` in `Notification` with each snapshot branch tied to version 1, and the field in the
  repository and the service. Verify: `notification/tests/integration/test_notifications_schema.py` passes with
  `test_nfr_com_08_database_requires_core_event_version` and
  `test_nfr_com_08_notifications_of_two_event_versions_stay_apart`;
  `test_fr_not_06_read_one_notification_with_delivered_at` returns the event's version; and
  `test_nfr_com_03_notification_snapshot_schema_follows_event_contracts` checks each branch's version. The
  service, the database check and the contract check each fail when their part is removed.
  (Refs: NFR-COM-08, NFR-COM-03, FR-HIS-01, TD-010)
- [x] 7.2 Update the documents the review found behind: the merge status of #80 and the merges instead of a
  rebase, the risk of unbounded snapshot size, the answer on a `CHECK` for fixed pairs (TD-003), the
  notification line under Versioning in `contracts/README.md`, and `docs/notification.md`. Verify:
  `openspec validate add-notification-history --strict` exits 0. (Refs: NFR-MNT-01, NFR-COM-03)

## Workflow follow-up

- Branch `feat/add-notification-history`. Commits `<type>(notification): ...`, each with the footer
  `Refs: <IDs>, add-notification-history/<task>`.
- PR: one approval from a reviewer who is not the author, with green CI. The PR states the merge order (#80,
  #81, then this), asks the web owner (#60) to review the contract and the core owner to review the reference
  to core's data schemas.
- Archive the change as the last commit of the PR when a human asks, then close #45.
