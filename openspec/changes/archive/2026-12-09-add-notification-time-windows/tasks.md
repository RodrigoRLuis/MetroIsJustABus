# Tasks

Assumptions recorded while planning (confirm in review):

- The notification owner decided two points on 2026-12-09:
  - a change outside a passenger's windows is held until the next window;
  - a window has days of the week, a start and an end.

  If either changes, update the design and the specs before any code.
- The web screen for the windows is the web owner's work. This change opens an issue for it once the contract is
  final (6.2), as #130 was opened for the previous change.

## 1. Contract

- [x] 1.1 Add the windows operations to `contracts/openapi/notification-v1.yaml`, before any code:
  - `getNotificationTimeWindows` and `replaceNotificationTimeWindows` on
    `/api/v1/notification-preferences/time-windows`, with `x-feature: FEAT-NOT-07` and `x-implemented: false`;
  - the `TimeWindow` and `NotificationTimeWindows` schemas, with examples;
  - descriptions of `delivered_at`, the history list and the read by id that say a held notification appears from
    its `delivered_at`.

  Verify: `python -m pytest -q tests/test_contracts.py -k notification` exits 0, and the schema examples validate.
  (Refs: FR-SUB-04, NFR-COM-03, TD-001, TD-002, TD-007)

## 2. Window rules

- [x] 2.1 Write `notification/subscriptions/windows.py`, with no I/O and no clock:
  - parsing, which gives a field-level reason for each malformed window;
  - `is_inside(windows, moment)`;
  - `next_opening(windows, moment)`.

  Unit tests go in `notification/tests/test_time_windows.py`. Name them in review.md:
  - `test_fr_sub_04_*` for a same-day window, a window past midnight, a whole-day window and overlapping windows;
  - `test_nfr_dat_03_spring_change_opens_when_the_clocks_jump`;
  - `test_nfr_dat_03_repeated_autumn_hour_is_inside_both_times`;
  - `test_nfr_dat_03_window_in_the_skipped_hour_opens_a_week_later`;
  - one test that compares `next_opening` with a minute-by-minute scan, for every kind of window and for moments
    across both 2026 change days.

  Verify: the tests pass, and mutants of each wall-clock rule and of each kind of candidate fail a test.
  (Refs: FR-SUB-04, NFR-DAT-03, NFR-TST-09, TD-002, TD-004, TD-009)

## 3. Storage and endpoints

- [x] 3.1 Add `notification/migrations/006_time_windows.sql` and its rollback. Add schema tests in
  `notification/tests/integration/test_time_windows_schema.py`:
  - the checks reject an unknown day, a repeated day, no days, seconds and a position out of range;
  - the app role can read and write the table;
  - the rollback drops the table.

  Verify: the schema tests pass against real PostgreSQL 17. (Refs: FR-SUB-04, NFR-DAT-01, TD-005)
- [x] 3.2 Implement `GET` and `PUT /api/v1/notification-preferences/time-windows`, and set `x-implemented: true`.
  - The service and repository replace the list under the passenger's advisory lock.
  - The API checks the token first, then the body.

  Tests:
  - unit tests in `notification/tests/test_subscription_api.py` for every malformed case of the spec and for
    `401` and `403`;
  - integration tests in `notification/tests/integration/test_subscription_endpoints.py`:
    `test_fr_sub_04_passenger_replaces_time_windows`, repeated replacement, independence from the event types and
    from other passengers, and `503` with the database down.

  Verify: those tests and `python -m pytest -q tests/test_contracts.py -k notification` pass.
  (Refs: FR-SUB-04, NFR-SEC-01, NFR-SEC-08, NFR-COM-03, NFR-COM-05, NFR-COM-06, TD-001, TD-005)

## 4. Delivery and history

- [x] 4.1 Hold notifications on delivery:
  - the event service takes an injected clock and computes each passenger's time with `next_opening`;
  - the repository reads the matched passengers with their windows, then stores the notifications with
    `GREATEST(time, now())`;
  - `Result` gains the held count.

  Tests:
  - unit tests in `notification/tests/test_event_service.py`;
  - integration tests in `notification/tests/integration/test_delivery.py` for each scenario of "Hold a
    notification until the passenger's time window":
    - `test_fr_sub_04_change_before_window_held_until_it_opens`;
    - inside a window;
    - after the last window of the week;
    - past midnight;
    - both daylight-saving days;
    - without windows;
    - a redelivery while held;
    - windows changed while held.
  - a failure test in `notification/tests/integration/test_event_worker.py`: the database fails after the
    passengers were read and before the commit, and then each held notification is stored once.

  Verify: those tests pass against real PostgreSQL 17 and RabbitMQ 4. (Refs: FR-SUB-04, FR-NOT-02, FR-NOT-03,
  NFR-DAT-03, NFR-REL-01, TD-003, TD-004, TD-006, TD-008)
- [x] 4.2 Show only delivered notifications in the history: the list and the read by id add
  `delivered_at <= now()`. Integration tests in `notification/tests/integration/test_notification_endpoints.py`:
  - `test_fr_not_06_held_notification_not_listed_until_delivered`;
  - `test_fr_not_06_held_notification_not_found_until_delivered`;
  - in both, the notification shows once its `delivered_at` has passed.

  Verify: those tests and the existing history tests pass. (Refs: FR-NOT-06, FR-SUB-04, NFR-SEC-01, TD-007)
- [x] 4.3 Delete the windows with the account: add `notification_time_windows` to the account's data, and extend
  the account deletion test to windows. Verify: the deletion tests pass, and no log line has the account id.
  (Refs: FR-ACC-05, NFR-DAT-01, NFR-SEC-06, TD-005)
- [x] 4.4 Log the held count: `accepted, N notifications, M held`, where the `, M held` part appears only when M is
  above 0, without account ids. Verify: a worker test checks the line and the absence of account ids.
  (Refs: NFR-OBS-01, NFR-SEC-06, TD-006)

## 5. Documentation

- [x] 5.1 Update `docs/notification.md`: the windows endpoints, what a window means, held delivery, the history
  filter and the data table. Verify: `grep` finds `time-windows`, `held` and `Europe/Lisbon` in the document.
  (Refs: FR-SUB-04, NFR-MNT-01)

## 6. Integration checks

- [x] 6.1 Run the full validation: CI's test command against real PostgreSQL 17 and RabbitMQ 4 with the
  definitions loaded, ruff, `openspec validate --all --strict` and `docker compose --env-file .env.example config`.
  Then run a compose smoke check:
  1. a passenger sets a window that opens in the next minutes;
  2. a change published through the broker is held;
  3. the change is not listed before the window opens, and is listed from then on.

  (Refs: NFR-TST-07, FR-SUB-04)
- [x] 6.2 With the notification owner's approval, open an issue for the web owner: a screen to read and replace
  the windows through the new endpoints. Record its number as the follow-up of the deferred web claim.
  (Refs: FR-SUB-04)
- [x] 6.3 Write `openspec/changes/add-notification-time-windows/review.md`. Give each claim its command, its exit
  code and a PASS or DEFERRED verdict, including the mutation checks of 2.1. Mark the web screen DEFERRED, with the
  issue of 6.2 as its follow-up. Verify: `openspec validate add-notification-time-windows --strict` exits 0.
  (Refs: NFR-MNT-01, NFR-TST-07, NFR-TST-09)
- [x] 6.4 Review follow-ups from the automated review of `b3532fb` on #135:
  - the log line with the held count goes into the spec, as a MODIFIED "Delivery logs without personal data";
  - "Passenger removes their windows" says that *later* notifications are no longer held, as TD-008 and
    "Windows changed while a notification is held" say;
  - merge `main` after #116.

  Verify: `openspec validate add-notification-time-windows --strict` exits 0, and the notification tests pass.
  (Refs: NFR-OBS-01, NFR-MNT-02, TD-008)

## Workflow follow-up

- Branch `feat/add-notification-time-windows`.
- Commits:
  - code and tests use `<type>(notification): ...`;
  - the change's specs use `spec(spec)`;
  - each commit has the footer `Refs: <IDs>, add-notification-time-windows/<task>`.
- PR: closes #46 and needs one approval from a reviewer who is not the author, with green CI. The web owner is
  asked to review the contract, because the web will use it.
- Archive the change as the last commit of the PR, when a human asks.
