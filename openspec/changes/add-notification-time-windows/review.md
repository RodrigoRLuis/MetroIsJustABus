# Review: add-notification-time-windows

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-09): macOS 26.7.3, Python 3.11.15 in the venv used for the earlier notification
changes. Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against `postgres:17-alpine` and
`rabbitmq:4-management-alpine` started by hand on a private pair of ports (56432 and 56672), with the broker's
definitions loaded by `infra/rabbitmq/load-definitions.sh`. Another session worked on #133 in the main checkout
at the same time, so this change was applied in a separate git worktree. The branch starts from `main` at #129
(`6b15f2b`) and merges `main` after #132 and #133 (`237012c`).

## Evidence

### 1.1 Contract

- Claim: `contracts/openapi/notification-v1.yaml` has `getNotificationTimeWindows` and
  `replaceNotificationTimeWindows` on `/api/v1/notification-preferences/time-windows`, with `x-feature:
  FEAT-NOT-07`, before any code (`b1de69b`, with `x-implemented: false`; 3.2 sets it to `true`). The
  `NotificationTimeWindows` schema allows at most 10 windows. `TimeWindow` has one to seven distinct days from
  `mon` to `sun`, and `start` and `end` as `LocalTime` (`HH:MM`, `00:00` to `23:59`). The descriptions of
  `listNotifications`, `getNotification` and `delivered_at` say a held notification appears from its
  `delivered_at`. Planned operations carry `x-implemented: false`, as in core's and ticketing's contracts, and
  the route test of `notification/tests/test_subscription_api.py` now compares the app's routes with the
  operations marked `true`, and checks that every operation has the flag.
- Command: `EVENT_CONTRACT_BASE_REF=$(git rev-parse origin/main) python -m pytest -q tests/test_contracts.py -k
  notification` (42 passed); the whole `tests/test_contracts.py` (253 passed), where
  `test_nfr_com_03_contract_examples_validate` collects the 8 new examples and the operation count is now 10;
  `python -m pytest -q notification/tests/test_subscription_api.py -k "routes_match or passenger_token"` (7
  passed). The schema rejects a repeated day, `7:00` and `24:00`.
- Exit code: 0
- Verdict: PASS

### 2.1 Window rules

- Claim: `notification/subscriptions/windows.py` has no I/O and no clock. It parses a list of windows with a
  reason for each malformed field (`time_windows[0].days must not repeat a day.`), never the value, and has
  `is_inside(windows, moment)`, `next_opening(windows, moment)` and `held_until(windows, moment)`. A moment is
  inside a window when its `Europe/Lisbon` wall-clock time is on a listed day, from `start` (included) to `end`
  (not included). A window whose `end` is before its `start` belongs to the day it starts, and `start == end`
  lasts the whole day. `next_opening` takes as candidates every window start over 15 local days, in both folds
  of a repeated hour and none in a skipped one, plus every clock change in that span, and returns the earliest
  candidate after the moment that is inside a window (TD-004).
- Command: `python -m pytest -q notification/tests/test_time_windows.py` (47 passed). It has
  `test_fr_sub_04_*` tests for a same-day, a past-midnight, a whole-day and overlapping windows,
  `test_nfr_dat_03_spring_change_opens_when_the_clocks_jump`,
  `test_nfr_dat_03_repeated_autumn_hour_is_inside_both_times`,
  `test_nfr_dat_03_window_reentered_when_the_clocks_go_back`,
  `test_nfr_dat_03_window_in_the_skipped_hour_opens_a_week_later`, 13 malformed cases, and
  `test_nfr_dat_03_next_opening_matches_minute_scan`: six kinds of window, each across both 2026 change days
  (2026-03-29 and 2026-10-25), comparing `next_opening` with a minute-by-minute scan of `is_inside` for more than
  100 moments per case. `python -m ruff check` passed.
- Independent check (mutation, NFR-TST-09): each change below was made to `windows.py`, the test file was run
  and the file was restored (`diff` clean afterwards). Each one failed at least one test.
  - `end` included in the window.
  - `start == end` not treated as a whole day.
  - No past-midnight part on the next day.
  - No clock changes among the candidates.
  - Only the first fold of a repeated hour.
  - A search of 8 days instead of 15.
  - Candidates returned without the inside check.
  - The wrong previous day for a past-midnight window.
- Exit code: 0
- Verdict: PASS

### 3.1 Storage

- Claim: `notification/migrations/006_time_windows.sql` adds `notification_time_windows (account_id, position,
  days, start_time, end_time)` with primary key `(account_id, position)`. Checks reject a position outside 0 to
  9, an unknown, repeated or missing day (function `notification_days_valid`) and times with seconds. The
  application role can read and write the table. The rollback drops the table and the function.
- Command: with the private containers, `python -m pytest -q
  notification/tests/integration/test_time_windows_schema.py tests/integration/test_migrations.py` (30 passed):
  8 malformed rows rejected, the application role writes, the previous release (001 to 005) is unchanged, the
  rollback of 006 drops the table and the function, and `test_migrations` now expects
  `notification_time_windows` among notification's tables and finds the same schema after rollback and apply.
- Exit code: 0
- Verdict: PASS

### 3.2 Endpoints

- Claim: `GET` and `PUT /api/v1/notification-preferences/time-windows` read and replace the whole list. The
  token is checked first, then the body. The replacement deletes and inserts under the account's advisory lock
  in one transaction, so retried or concurrent `PUT`s leave exactly one whole list. The event types are not
  touched. Both operations are `x-implemented: true`.
- Command: `python -m pytest -q notification/tests/test_subscription_api.py
  notification/tests/test_notification_api.py` (97 passed): 14 malformed bodies answer `400`, and both
  operations are in the `401`, `403` and `503` tables. With the private containers, `python -m pytest -q
  notification/tests/integration/test_subscription_endpoints.py` (23 passed), with
  `test_fr_sub_04_passenger_replaces_time_windows`, a repeated `PUT`, 8 concurrent `PUT`s that leave one whole
  list, a malformed `PUT` that leaves the stored list, independence from the event types and from another
  passenger, and `test_nfr_com_03_time_windows_endpoints_match_contract`, which validates the `200`, `400`,
  `401`, `403` and `503` answers of both operations against the contract. `tests/test_contracts.py -k
  notification` (42 passed).
- Independent check (mutation): without the account lock, the concurrent test failed in 3 runs out of 3; without
  the `DELETE` before the inserts, 4 tests failed; restored.
- Exit code: 0
- Verdict: PASS

### 4.1 Held delivery

- Claim: the event service takes an injected clock (`utc_now` in production). The repository reads the matched
  passengers, with the same conditions as before, and then their windows. The service gives each passenger
  `held_until(windows, moment)`: none inside a window or without windows, otherwise the next opening. One
  `INSERT ... SELECT FROM unnest(...)` stores every notification with `GREATEST(time, now())` and returns which
  rows are held. `Result` has the held count.
- Found while applying: the design said `COALESCE(time, now())`. With a worker clock behind the database, that
  could store a time before `now()` and place a notification below pages already read. TD-006 and task 4.1 now
  say `GREATEST`, which ignores a missing time in PostgreSQL, with the reason.
- Command: `python -m pytest -q notification/tests -m "not integration"` (355 passed), with unit tests for a held
  and an immediate passenger, `accepted, 2 notifications, 1 held`, and a change that matches nobody. With the
  private containers, `python -m pytest -q notification/tests` (487 passed). `test_delivery.py` has one test
  for each scenario of "Hold a notification until the passenger's time window", with
  `test_fr_sub_04_change_before_window_held_until_it_opens`. They inject moments in 2036, after the database's
  clock, because `GREATEST` would otherwise replace a past time with `now()`: inside a window (delivered at
  once), before it (Tuesday 07:00), after the last window of the week (Monday 07:00), past midnight (Saturday
  01:00 at once, 03:00 the next Friday at 22:00), the spring change (00:45 on 2036-03-30, held until
  `01:00:00Z`), the autumn change (`00:50Z` on 2036-10-26, held until `01:15:00Z`), a passenger without windows
  next to a held one, a clock far behind the database (stored at `now()`, not counted as held), a redelivery
  while held (`duplicate`, still one row at 07:00) and windows removed while held (the held row keeps 07:00, the
  next change is delivered at once). In `test_event_worker.py`,
  `test_nfr_rel_01_database_fails_before_commit_held_notification_stored_once` stores the notifications and then
  fails before the commit: after the retries of 1, 2, 4 and 8 s nothing is stored and the event is still
  queued; the next runs store Ana's notification at 07:00 and Rui's at once, once each.
- Independent check (mutation): `GREATEST` replaced by `COALESCE` (1 failed); `RETURNING false` (4 failed); the
  windows ignored (10 failed); the injected clock ignored (13 failed); `deliver` called when nobody matched (1
  failed); restored.
- Exit code: 0
- Verdict: PASS

### 4.2 History

- Claim: the list, the page after a cursor and the read by id add `delivered_at <= now()`. A held notification
  is not listed and reads as `404 NOTIFICATION_NOT_FOUND` until its time, then shows at the top of a new first
  page.
- Found while applying: the filter on the page after a cursor first survived its mutant, because a real cursor
  already lies before every held row. Cursors are not signed, though, so a passenger can make one up with a later
  position, and without the filter it shows their held notification early. The list test now uses such a cursor,
  and TD-007 records why the page after a cursor filters too.
- Command: with the private containers, `python -m pytest -q
  notification/tests/integration/test_notification_endpoints.py notification/tests/test_notification_api.py
  notification/tests/test_notification_service.py` (68 passed), with
  `test_fr_not_06_held_notification_not_listed_until_delivered` (first page, page after a real cursor, page
  after a made-up later cursor, then listed first once the database clock passes `delivered_at`) and
  `test_fr_not_06_held_notification_not_found_until_delivered` (`404`, then `200` with the stored
  `delivered_at`). `tests/test_contracts.py -k notification` (42 passed).
- Independent check (mutation): the filter removed from the first page (1 failed), from the page after a cursor
  (1 failed), from the read by id (1 failed), and moved one hour late (2 failed); restored.
- Exit code: 0
- Verdict: PASS

### 4.3 Account deletion

- Claim: `core.account.deleted` also deletes the account's rows in `notification_time_windows`, in the same
  transaction as its other data, and the log line counts them without the account id.
- Command: with the private containers, `python -m pytest -q
  notification/tests/integration/test_event_service_database.py
  notification/tests/integration/test_event_worker.py notification/tests/test_event_service.py
  notification/tests/test_worker.py` (68 passed). The deletion removes Ana's two windows and keeps Rui's two; a
  deletion that fails midway keeps them. Through the queue, the log line is `account data deleted: 1
  subscriptions, 1 notification_preferences, 1 notification_time_windows, 1 notifications`, and the captured logs
  have no account id.
- Independent check (mutation): with the windows table left out of the deletion, 3 tests failed; restored.
- Exit code: 0
- Verdict: PASS

### 4.4 Log line

- Claim: the outcome line is `accepted, <n> notifications, <m> held`. The `held` part appears only when `m` is
  above 0, and the line has no account id. `Result.describe()` gives it since 4.1.
- Command: `python -m pytest -q notification/tests/integration/test_event_worker.py -k obs_01` (2 passed).
  `test_nfr_obs_01_held_count_logged_without_account_ids` runs the production `handle_event`, with its own
  clock, for a change that reaches three passengers. Ana's only window is two days ahead in Lisbon, so the line
  is `accepted, 3 notifications, 1 held`, none of the three account ids is in the captured logs, and Ana's
  `delivered_at` is one to three days after the database's `now()`. The earlier test still logs `accepted, 2
  notifications`.
- Independent check (mutation): the `held` part dropped (2 failed), or always shown (2 failed); restored.
- Exit code: 0
- Verdict: PASS

### 5.1 Documentation

- Claim: `docs/notification.md` says time windows are implemented. It lists both endpoints, and adds a "Time
  windows" section on the shape and meaning of a window on the `Europe/Lisbon` wall clock, held delivery with
  examples, the daylight-saving rules, the history filter, and that a change of windows applies to later
  deliveries only. It also covers `delivered_at` for a held notification, deletion with the account, the log
  line with `1 held`, and the `notification_time_windows` table.
- Command: `grep -c` over the document finds `time-windows` (3), `held` (8) and `Europe/Lisbon` (1);
  `openspec validate --all --strict` passed.
- Exit code: 0
- Verdict: PASS

### 6.1 Full validation and compose smoke check

- Claim: CI's checks pass on the branch after the merge of `main` with #132 and #133 (`237012c`). In the compose
  topology, a change published through the broker to a passenger outside their only window is held until the
  window opens: it is not listed and reads as `404` before, and is listed and read from its `delivered_at` on.
- Commands and results, on `237012c`:
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `openspec validate --all --strict`: 12 passed, exit 0.
  - `docker compose --env-file .env.example config`: exit 0.
  - `CI=true python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification` with
    `EVENT_CONTRACT_BASE_REF` at `origin/main` (`88b5930`) and the private containers: 1423 passed, 1 skipped
    (498 integration tests collected), exit 0, in 9 min 15 s. Line coverage: `notification/events/repository.py`
    and `service.py`, `notification/notifications/repository.py` and every module of
    `notification/subscriptions/` except `windows.py` at 100%.
  - `windows.py` was at 99%. The bisection of `first_with_offset` never moved its upper end, because Lisbon's
    changes fall on whole UTC hours, which the hourly scan meets exactly. `b4f5940` adds
    `test_nfr_dat_03_clock_change_found_inside_an_interval`, with two intervals that do not start on the hour:
    `python -m pytest -q notification/tests -m "not integration" --cov=notification.subscriptions.windows`
    gives 357 passed and 100%, and `python -m ruff check notification` passed. The full run was not repeated
    for this unit test alone.
- Compose smoke (`zsh smoke-46.zsh`, a separate project `-p metro-smoke-46`, an env file from
  `infra/dev_keys.py` in the session scratchpad and the local RabbitMQ cookie override), on `237012c`:
  1. `notification-migrate` exited 0 and `notification_time_windows` exists. `notification-worker` and
     `core-dispatcher` were healthy. A passenger registered (201) and logged in through core, and subscribed to a
     line through notification (201).
  2. The passenger stored one window that opened three minutes later, Wednesday from 16:44 to 17:14 Lisbon time
     (`PUT` 200, and `GET` 200 with the same window). The event types stayed the default four.
  3. `core.trip.delayed` for a trip of that line, built from the contract's example without a cause and
     published with core's `EventPublisher` from the dispatcher's container: the worker logged `accepted, 1
     notification, 1 held`, and the stored `delivered_at` was `2026-12-09T16:44:00+00:00`, the window's opening.
  4. At 16:41:26 UTC the list was empty and the notification's id answered `404 NOTIFICATION_NOT_FOUND`.
  5. At 16:44:02 UTC the list had that notification, `core.trip.delayed`, `delivered_at`
     `2026-12-09T16:44:00Z`, and its id answered `200`.
  6. No access token, password, or URL with a password appeared in the 88 log lines of core, core-dispatcher,
     notification and notification-worker, and the passenger's account id did not appear in notification's
     logs. `down -v` removed the project's containers and volumes, and the env file was deleted.
- Exit code: 0 for every command above.
- Verdict: PASS

### 6.2 Issue for the web screen

- Claim: with the notification owner's approval, #134 ("Passenger Web App: Set notification time windows") was
  opened on 2026-12-09 for the web owner, with the label `component:frontend`. It describes both endpoints, the
  shape and meaning of a window, and that the history screen needs no change, and asks for a screen to read,
  add, change and remove windows. It is the follow-up of the deferred web claim below.
- Command: `gh issue view 134 --json number,title,labels,assignees` (134, the title above, `component:frontend`,
  assigned to the web owner).
- Exit code: 0
- Verdict: PASS

### 6.3 Review

- Claim: this file has one entry per task with the command run, its exit code and a verdict, and the mutation
  checks of the window rules (2.1), the replacement (3.2), held delivery (4.1), the history filter (4.2),
  account deletion (4.3) and the log line (4.4).
- Command: `openspec validate add-notification-time-windows --strict`.
- Exit code: 0
- Verdict: PASS

### 6.4 Review follow-ups

- Claim: after the automated review of `b3532fb` on #135, the change's notifications delta modifies "Delivery
  logs without personal data": the accepted line gives the number of held notifications when there is any, with
  the scenario "Accepted change with a held notification logged" (`accepted, 3 notifications, 1 held`), which
  4.4's test checks. "Passenger removes their windows" says that later notifications are no longer held, as TD-008
  and "Windows changed while a notification is held" say (`bf9769b`). The proposal's requirement list also names
  FR-NOT-03, NFR-SEC-06 and NFR-OBS-01, which the specs and tasks already referred to. `main` with #116 is merged
  in `91a4281`; it shares only `tests/test_contracts.py` with this branch, in another part of the file, and
  merged without conflict.
- Command: `openspec validate add-notification-time-windows --strict` (valid) and `openspec validate --all
  --strict` (13 passed, with #116's change). On `91a4281`, CI's command with `EVENT_CONTRACT_BASE_REF` at
  `origin/main` (`8664e99`) and the private containers: 1608 passed, 1 failed, 1 skipped (563 integration tests
  collected), in 11 min 44 s. Ruff and `docker compose --env-file .env.example config` exit 0. Line coverage of
  `notification/events/repository.py`, `service.py`, `notification/notifications/repository.py` and
  `notification/subscriptions/windows.py` is 100%.
- The failure is #116's `test_fr_dis_04_long_cancellation_within_statement_timeout`, a core test that posts an
  open-ended cancellation of about 4,600 trips and needs every statement inside core's 150 ms timeout. It
  answered `503 DEPENDENCY_UNAVAILABLE`. This branch changes no core file. Run alone on this branch it failed
  twice and passed once, and on `main` itself (`8664e99`, in a temporary worktree) it failed twice out of two,
  with the machine's load average at 6.5 while another session ran its own tests. CI runs it on its own runner.
- Exit code: 0 for the validation of the specs, ruff and compose; 1 for the full suite, because of that core test
  only.
- Verdict: PASS for this change's follow-ups. The core test's timing is outside this change.

## Summary

| Claim | Verdict |
|---|---|
| Contract for the windows endpoints, before any code (1.1) | PASS |
| Window rules on the Lisbon wall clock, checked against a minute scan (2.1) | PASS |
| Table, checks and rollback (3.1) | PASS |
| Read and replace the windows, under the account's lock (3.2) | PASS |
| Held delivery in the event's transaction, across daylight-saving changes and failures (4.1) | PASS |
| History shows a held notification only from its `delivered_at` (4.2) | PASS |
| Windows deleted with the account (4.3) | PASS |
| Held count in the log, no account ids (4.4) | PASS |
| Documentation (5.1) | PASS |
| Full validation and compose smoke of a held change (6.1) | PASS |
| Issue for the web screen opened (6.2) | PASS |
| Review follow-ups: held count in the log requirement, wording, merge after #116 (6.4) | PASS |
| Web screen for the windows | DEFERRED |

## Deferred

| Claim | Why it could not run | Follow-up |
|---|---|---|
| Web screen for the windows | Web is the web owner's code, and this change only adds the API. Until a screen exists, a passenger can set windows only through the API. | #134, assigned to the web owner (6.2). |
