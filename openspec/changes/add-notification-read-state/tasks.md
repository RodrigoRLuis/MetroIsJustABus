# Tasks

Assumptions recorded while planning (confirm in review):

- The notification owner decided two points on 2026-12-10:
  - the read state is a nullable `read_at` column with `GRANT UPDATE (read_at)`, which amends history TD-004;
  - a future `up_to` counts as now.

  If either changes, update the design and the specs before any code.
- No requirement ID names the read state. #164 traces it to FR-NOT-02 and FR-NOT-06, and this change uses those.
  An ID of its own would be an edit to `requirements.md` for human approval.
- The web side (badge, polling, marking read when the list opens) is #162, owned by the web owner. This change
  touches no web code.

## 1. Contract

- [x] 1.1 Update `contracts/openapi/notification-v1.yaml`, before any code:
  - `markNotificationRead` on `POST /api/v1/notifications/{notification_id}/read`;
  - `markNotificationsRead` on `POST /api/v1/notifications/read`;
  - `getUnreadNotificationCount` on `GET /api/v1/notifications/unread-count`.

  All three carry `x-feature: FEAT-NOT-06`, `x-consumers: [web]`, `x-implemented: false`, passenger security and
  their `400`, `401`, `403`, `404` and `503` responses as the spec lists them. Also:
  - add the `MarkNotificationsRead` and `UnreadNotificationCount` schemas, with examples;
  - add a required, nullable `read_at` to `Notification`, and `read_at` to its examples, one of them null;
  - change the wording of `Notification` and `getNotification` as TD-007 says.

  Contract tests in `tests/test_contracts.py`:
  - `test_fr_not_06_read_state_operations_declared`: the three operations, their feature, consumers, security and
    error codes;
  - `test_nfr_com_08_notification_keeps_previous_fields`: the seven previous fields of `Notification`, their
    types, and the list and read parameters are unchanged.

  Verify: `python -m pytest -q tests/test_contracts.py -k notification` exits 0, and every example validates.
  (Refs: FR-NOT-06, NFR-COM-03, NFR-COM-08, NFR-SEC-01, TD-003, TD-005, TD-007)

## 2. Storage

- [x] 2.1 Add `notification/migrations/007_read_state.sql` and `007_read_state.rollback.sql`: the column, the
  check, the grant, the backfill and the partial index of TD-001, TD-002 and TD-006.

  Schema tests in `notification/tests/integration/test_notifications_schema.py`:
  - rename `test_fr_his_01_application_role_cannot_update_notifications` to
    `test_fr_his_01_application_role_cannot_update_notification_content`, keeping every content column it tries
    to update;
  - `test_fr_his_01_application_role_can_set_read_at`: the update succeeds and the other columns are unchanged;
  - `test_fr_his_01_read_at_before_delivery_rejected`: the check rejects it;
  - `test_fr_not_06_history_before_migration_starts_read`: apply migrations 001 to 006, store delivered and held
    notifications, apply 007; the delivered ones have `read_at` and the held one does not;
  - `test_nfr_dep_08_read_state_rollback`: after the rollback the column, the index and the grant are gone.

  Verify: those tests and `tests/integration/test_migrations.py` pass against real PostgreSQL 17.
  (Refs: FR-HIS-01, FR-NOT-06, NFR-DAT-01, NFR-DEP-08, TD-001, TD-002, TD-006)

## 3. Service, repository and endpoints

- [x] 3.1 Return `read_at` in the list and in the read by id: add it to the repository's `COLUMNS`, and map it in
  `notification(row)` with `utc()` or `None`.

  Tests:
  - unit tests in `notification/tests/test_notification_service.py`;
  - `test_fr_not_06_new_notification_is_unread` and `test_nfr_dat_03_read_at_returned_in_utc` in
    `notification/tests/integration/test_notification_endpoints.py`.

  Verify: those tests and the existing history tests pass. (Refs: FR-NOT-02, FR-NOT-06, NFR-DAT-03, TD-007)
- [x] 3.2 Move `json_object` from `notification/subscriptions/api.py` to `notification/api_support.py`, and add
  `parse_up_to`: the `utc_instant` pattern, a real date and time, microseconds kept. Verify: the subscription API
  tests still pass, and unit tests in `notification/tests/test_notification_api.py` cover a local time, an offset,
  `+00:00`, a missing field, an extra field, a non-object body and seven fractional digits, each answering `400
  VALIDATION_ERROR`. (Refs: NFR-SEC-08, NFR-DAT-03, TD-005, TD-008)
- [x] 3.3 Implement the three operations in the repository, the service and the API, as TD-004, TD-006 and
  TD-008 describe, and set `x-implemented: true`.

  Unit tests in `notification/tests/test_notification_api.py`:
  - extend `test_nfr_sec_01_every_notification_route_requires_passenger_token` and
    `test_nfr_com_05_notification_history_database_unavailable_returns_503` to the three routes;
  - `test_nfr_sec_01_token_is_checked_before_up_to`;
  - `test_fr_not_06_unread_count_route_is_not_a_notification_id`.

  Integration tests in `notification/tests/integration/test_notification_endpoints.py`, one for each scenario of
  the three ADDED requirements:
  - `test_fr_not_06_mark_one_notification_read`;
  - `test_nfr_com_06_mark_read_twice_keeps_first_read_at`;
  - `test_nfr_sec_01_mark_other_passengers_notification_returns_404`;
  - `test_fr_not_06_mark_held_notification_returns_404`;
  - `test_fr_not_06_each_passenger_has_own_read_state`;
  - `test_fr_not_06_read_up_to_newest_clears_count`;
  - `test_fr_not_06_read_up_to_leaves_later_notifications_unread`;
  - `test_nfr_sec_01_read_up_to_leaves_other_passengers_unread`;
  - `test_fr_not_06_future_up_to_leaves_held_notification_unread`;
  - `test_nfr_dat_03_read_up_to_on_night_clocks_go_back`;
  - `test_nfr_com_06_concurrent_read_up_to_sets_read_at_once`, with two connections;
  - `test_fr_not_06_unread_count`, `test_fr_not_06_unread_count_without_notifications` and
    `test_fr_not_06_held_notification_counts_once_delivered`;
  - `test_nfr_prf_01_unread_count_long_history`: 10,000 notifications with 50 unread, under 500 ms, and the plan
    uses `notifications_account_unread_idx`;
  - `test_nfr_com_05_mark_read_database_unavailable_changes_nothing`.

  Verify: those tests, the route test `test_nfr_com_03_implemented_routes_match_contract` (in
  `notification/tests/test_subscription_api.py`) and
  `python -m pytest -q tests/test_contracts.py -k notification` pass against real PostgreSQL 17.
  (Refs: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-SEC-08, NFR-COM-05, NFR-COM-06, NFR-DAT-03, NFR-PRF-01, NFR-TST-06,
  TD-003, TD-004, TD-006, TD-008)
- [x] 3.4 Extend the account deletion test in `notification/tests/integration/test_event_service_database.py` to
  read and unread notifications. Verify: both are deleted, and no log line has the account id.
  (Refs: NFR-DAT-01, TD-001)

## 4. Documentation

- [x] 4.1 Update `docs/notification.md`:
  - the three operations in the Passenger API table;
  - the read state rules: unread on delivery, marking once, `up_to` capped at now, held notifications;
  - `read_at` of history delivered before the release is the migration's time;
  - the data table, and the rollback that drops the read state.

  Verify: `grep` finds `unread-count`, `read_at` and `up_to` in the document. (Refs: FR-NOT-06, NFR-MNT-01)

## 5. Integration checks

- [ ] 5.1 Run the full validation:
  - CI's test command against real PostgreSQL 17 and RabbitMQ 4, with the definitions loaded;
  - ruff;
  - `openspec validate --all --strict`;
  - `docker compose --env-file .env.example config`.

  Then run a compose smoke check:
  1. publish a change through the broker for a subscribed passenger;
  2. the count is 1;
  3. read up to that notification's `delivered_at`;
  4. the count is 0 and the notification has a `read_at`.

  (Refs: NFR-TST-02, NFR-TST-07, FR-NOT-06)
- [ ] 5.2 Write `openspec/changes/add-notification-read-state/review.md`. Give each claim its command, its exit
  code and a PASS or DEFERRED verdict. Mark the web badge DEFERRED, with #162 as its follow-up. Verify:
  `openspec validate add-notification-read-state --strict` exits 0. (Refs: NFR-MNT-01, NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Branch `feat/add-notification-read-state`.
- Commits:
  - code and tests use `<type>(notification): ...`;
  - the change's specs use `spec(spec)`;
  - each commit has the footer `Refs: <IDs>, add-notification-read-state/<task>`.
- PR: closes #164 and needs one approval from a reviewer who is not the author, with green CI. The web owner is
  asked to review the contract, because #162 consumes it.
- Archive the change as the last commit of the PR, when a human asks.
