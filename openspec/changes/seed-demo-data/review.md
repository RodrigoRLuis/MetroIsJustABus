# Verification

Commands ran in the worktree of `feat/seed-demo-data` with the project virtualenv (Python 3.12.14, pytest,
ruff) on PATH, so `python` below is that interpreter. CI runs Python 3.11.

| Task | Claim | Command | Exit code | Verdict |
|---|---|---|---:|---|
| 1.1 | `load_config` names missing variables without values and refuses `replace-with-` passwords. `ApiClient` maps the backends to the proxy prefixes, sends the run's `X-Correlation-Id` on every request with a 10 s default timeout, and raises `ApiError` with the body's `error.code` and `correlation_id`, or with the run's id for a timeout, a refused connection or a non-JSON body (the proxy's 502/504). | `python -m pytest tests/test_demo_seed.py -q` | 0 | PASS, 13 tests, including the five named in the task |
| 1.1 | `infra` is first-party for ruff, and lint passes with the new module. | `make lint` (ruff on `PYTHON_SOURCES`, then the web build) | 0 | PASS |
| 1.2 | `.env.example` lists `DEMO_BASE_URL`, `DEMO_PASSENGER_EMAIL` and `DEMO_PASSENGER_PASSWORD` with dummy values, and the committed passwords are refused by `load_config`. | `python -m pytest tests/test_demo_seed.py -q -k "demo_variables or missing_variable or placeholder"` | 0 | PASS, 3 tests |
| 1.2 | The compose file still renders with `.env.example`. | `docker compose --env-file .env.example config` | 0 | PASS |
| 2.1 | `build_plan(service_day)` gives 22 stops, lines 10/20/30/40 with interchanges Central Square, Riverside Station and Market Hall, departures 00:00-23:59 and travel times core accepts, last arrivals past midnight (line 20: 24:29 weekdays, 24:24 weekends; line 40: 24:25), a line-40 trip under way at every minute of every weekday pair, capacity 10 on line 30, a window of 2026-12-10 to 2027-01-08, and weekday/weekend schedules sharing no day. | `python -m pytest tests/test_demo_seed.py -q`, then `python -m ruff check infra tests/test_demo_seed.py` | 0, 0 | PASS, 21 tests, including the seven named in the task |
| 2.1 | The plan gives about 9,000 trips over 30 days, the largest schedule about 2,400 (design). | A one-off count over `build_plan(date(2026, 12, 10))` | 0 | PASS: 9,336 trips; line 10 weekdays 2,376. Publication skips runs already started on the first day. |
| 3.1 | Staff part against a fake proxy that serves the contracts' bodies from memory: active stops matched by name (a deactivated one is not); line codes matched ignoring case, `409 LINE_CODE_TAKEN` re-read as existing, a deactivated line stops the run naming it, a differing line warned with no `PATCH` and its schedules still reconciled; schedules by name within the line (draft published, published skipped, past `valid_to` warned, withdrawn warned and not recreated), publication with a 60 s timeout and every other request 10 s; active ticket types by name, each create with a fresh UUID `Idempotency-Key`. | `python -m pytest tests/test_demo_seed.py -q -k "existing_stop or line_code or deactivated_line or differing_line or draft_schedule or published_schedule or expired_schedule or withdrawn_schedule or publication_uses or existing_ticket_type or idempotency_key or first_run"` | 0 | PASS, 13 tests: the eleven named in the task, plus the first full run and the letter-case match |
| 3.2 | Passenger part: `409 EMAIL_ALREADY_REGISTERED` treated as existing and signed in, `409 SUBSCRIPTION_ALREADY_EXISTS` kept, preferences `PUT` with all four event types on every run. | `python -m pytest tests/test_demo_seed.py -q -k "registered_passenger or existing_subscription or preferences_are"` | 0 | PASS, 3 tests |
| 3.3 | `main`: the dry run sends only reads and sign-ins; an API error exits 1 printing method, path, status, `error.code` and `correlation_id` (the run's own id when the proxy is unreachable); a configuration error exits 2 before any request; the second run's summary is `0 created` and leaves the state unchanged; the service day is the date in Europe/Lisbon; the output never holds a password, a token or the passenger's email. | `python -m pytest tests/test_demo_seed.py -q -k "dry_run_sends or exits_1 or exits_2 or second_run or never_contains or lisbon"` | 0 | PASS, 7 tests: the five named in the task, plus the unreachable proxy and the Lisbon service day |
| 3.1-3.3 | The whole file and lint after the three tasks. | `python -m pytest tests/test_demo_seed.py -q`, then `python -m ruff check infra tests/test_demo_seed.py` | 0, 0 | PASS, 44 tests |
| 3.4 | `make demo-seed` loads `$(DEMO_ENV_FILE)` (default `.env`, made absolute so `.` never searches `PATH`) with `set -a`, then runs `python -m infra.demo.seed $(ARGS)`; the target is in `.PHONY`. | `make -n demo-seed ARGS=--dry-run` and `make -n demo-seed DEMO_ENV_FILE=/opt/metroisjustabus/.env ARGS=--dry-run` | 0, 0 | PASS: both print `set -a; . "<absolute file>"; set +a; python -m infra.demo.seed --dry-run` |
| 3.4 | The target runs the stdlib-only seed with the system Python 3.14: against a closed port it prints the correlation id, the summary, then `code CONNECTION_FAILED` with the run's id, in that order when piped; a missing env file and `.env.example`'s placeholders both fail before any request. | `make demo-seed DEMO_ENV_FILE=<scratch file pointing at 127.0.0.1:9> ARGS=--dry-run 2>&1 \| cat`; `make demo-seed DEMO_ENV_FILE=<missing file>`; `make demo-seed DEMO_ENV_FILE=.env.example ARGS=--dry-run` | 2, 2, 2 (make; the seed exited 1, the shell 2, the seed 2) | PASS |
| 3.4 | Unit tests, lint and the compose render still pass. | `make validate` | 0 | PASS, 1,243 passed, 665 deselected (integration) |
| 4.2 | CI checks on the final code. | `make test`; `make lint`; `openspec validate seed-demo-data --strict` (local CLI 1.16.0); `npx -y @fission-ai/openspec@latest validate --all --strict` (resolved 2.3.0, the version CI installs) | 0, 0, 0, 0 | PASS: 1,243 passed, 665 deselected; ruff clean and web build; change valid; 15 of 15 items passed |
| 4.1 | Local run on a fresh stack (compose project `demo-seed`, host ports free per `ss -ltn`), following the README's "Demo data" commands as written: `make dev-keys`, real `STAFF_BOOTSTRAP_PASSWORD` and `DEMO_PASSENGER_PASSWORD` in `.env`, `make compose-up`, the staff bootstrap, the dry run, two real runs. | `make dev-keys`; `make compose-up`; `docker compose --env-file .env run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD core python -m core.accounts.bootstrap_staff` | 0, 0, 0 | PASS: all services healthy, `Staff account created.` |
| 4.1 | The dry run plans everything and writes nothing. | `make demo-seed ARGS=--dry-run` | 0 | PASS: `Summary: 40 would create, 0 exists, 8 would publish, 0 skipped, 1 would replace, 0 warning`; the passenger line says the sign-in was refused because the account is new |
| 4.1 | The first run creates the plan in 21 s; the second creates nothing. | `make demo-seed`, twice | 0, 0 | PASS: run 1 (correlation id `b7ebd4ec-903a-4e80-80f2-f1cca4c5b177`) `Summary: 40 created, 0 exists, 8 published, 0 skipped, 1 replaced, 0 warning`; run 2 (`70cbb2d4-d7c1-4886-a155-f7a567d676a2`) `Summary: 0 created, 32 exists, 0 published, 8 skipped, 1 replaced, 0 warning`, every entity line `exists`, `skipped` or `replaced` |
| 4.1 | The trips reached ticketing through core's outbox and the broker, not through backfill. | Read-only `SELECT`s on the local databases before any occupancy read: `count(*)` of core's `trips`, of ticketing's `trip_read_model`, and of core's `outbox_events` with `published_at is null`, repeated until drained | 0 | PASS: core 9,331 trips (2026-12-10 to 2027-01-08; the plan's 9,336 less five line-40 night runs already started at 02:13); the outbox drained at about 70 events/s, and at 02:16:08 UTC pending was 0 and ticketing held 9,331 |
| 4.1 | Through `/api/core`, four lines and 22 stops are listed; line-40 trips under way now are listed by `GET /api/core/api/v1/trips` and answered by ticketing's occupancy read; the demo passenger has two active subscriptions and all four event types. | `python3 verify_local.py` (a read-only scratch script through `DEMO_BASE_URL`; it prints no secret) at 10:53 UTC | 0 | PASS: lines `['10', '20', '30', '40']`, 22 stops; three line-40 trips under way (10:15, 10:30 and 10:45 departures), each `200` from `/api/ticketing/api/v1/trips/{trip_id}/occupancy` with capacity 60, occupancy 0 and `observed_at` 02:13:59 UTC, the publication time the events carried, not the 10:53 read; subscriptions to `line 10` and `stop Market Hall`, both active |
| 3.5 | The README section covers what the seed creates, the variables and where production keeps them, dry run first with the local and production commands, safe re-runs and no retries, one seed at a time, and the recovery path. Its local commands work as written. | Group 4.1 above, run from the section's commands | 0 | PASS. The production commands are verified by 4.3. |
| 4.3 | A team member with the production credentials runs the README's production commands: dry run, review of the plan, real run. Recorded here: the plan, the output and summary, the seed's commit and the commit from production's `GET /version`. | Not run in this session: the agent holds no production credentials, and a production write is a human's call. | — | DEFERRED. The team found a production run before merge not possible (2026-12-10), and task 4.3, design.md's rollout step 2 and the README now all say the run happens after the merge is deployed, from the deploy checkout with `make demo-seed` (`make` is installed on the VM). Follow-up: that run, recorded here; issue #148 stays open until then (the PR says `Refs #148`, not `Closes`). Until then the task stays unticked. The local run (4.1) covers the seed's behaviour; it does not cover production's existing data, the VM's Python and `.env`, or the production broker's load. |
| 5.1 | Every task of groups 1-4 has an entry above (4.3 as DEFERRED). The change still validates with review.md in place. | `openspec validate seed-demo-data --strict` with the local CLI 1.16.0 and with `npx -y @fission-ai/openspec@latest` (2.3.0) | 0, 0 | PASS |

## Team decision: no retries in the demo scripts (TD-010)

The seed makes every request with a timeout (10 s, 60 s for publication), and does not retry. This is
an exception to invariant 11 and to the retry part of NFR-COM-05, scoped to `infra/demo/`. The team
decided it on 2026-12-10 when the change was planned. It is not a failure of this change. The seed is a
one-off command that an operator watches. It stops at the first error with the method, path, status,
`error.code` and `correlation_id`. Every entity it completed is valid, so running it again is the retry.
The unit tests verify that it sends exactly one request at the failing step
(`test_nfr_dep_03_api_error_exits_1_with_code_and_correlation_id`).

## Drift between design, tasks, README, `.env.example` and delivery

- **`reconcile` signature.** TD-011 names `reconcile(client, plan, dry_run)`. The delivered function is
  `reconcile(client, plan, config, *, dry_run, report)`, because it signs in the staff and the passenger
  itself and prints through `report`.
- **`ApiError` details.** The design does not name codes for failures without a service error body. The
  client uses `TIMEOUT`, `CONNECTION_FAILED` (no HTTP response) and `INVALID_RESPONSE` (a 502/504 page
  or any non-JSON body), all with the run's correlation id. `path` includes the proxy prefix, such as
  `/api/core/api/v1/admin/stops`, so the request can be reproduced.
- **Outcome words.** Task 3.3 lists five (created, exists, published, skipped, warning). The preferences
  `PUT` reports a sixth, `replaced`, the word of the TD-003 table. A dry run prints `would create`,
  `would publish` and `would replace` instead of the write words.
- **Dry-run passenger.** TD-007 says the dry run shows when the account will be created. The only
  read-only probe is a sign-in, and a `401` means either a new account or another password. The
  dry-run line says both. With a wrong password, the real run stops with `401 INVALID_CREDENTIALS`.
- **Exit code for a deactivated line.** The design names exit 1 for API errors. A deactivated line,
  which stops the run without an API error, also exits 1, with a message naming the line.
- **Makefile.** `DEMO_ENV_FILE` is made absolute (`$(abspath ...)`), because POSIX `sh` searches `PATH`
  for `. name` without a slash. Not in the task text, behaviour as specified.
- **Order of the local steps.** Task 4.1 lists `make compose-up` before `make dev-keys`. The README,
  following the design's rollout, puts `make dev-keys` first, because core refuses to start with the
  placeholder key. The README also says `STAFF_BOOTSTRAP_PASSWORD` needs a real value before the staff
  bootstrap, since the seed refuses `replace-with-` passwords (TD-009). The design's rollout does not
  mention this.
- **Line 20 on weekends.** The design gives the last arrival of line 20 as about 24:29, the weekday
  value. Its weekend schedule (every 20 min to 23:40) arrives at 24:24. Both are past midnight, as
  NFR-DAT-03 asks.
- **Python version.** The README asks for Python 3.11 or later. The unit tests ran on 3.12 and the make
  target on the system's 3.14. CI runs the tests on 3.11.
- **Subscription lookup (review fix).** The plan matched subscriptions by `409` on create. A paused
  subscription answers `409` too, so the seed now reads `GET /api/v1/subscriptions` and warns about a
  paused one (see "Review fixes"). TD-003's table, the cross-component table and task 3.2 were updated to
  match, so this is no longer drift.
- `.env.example` and the README match the delivered variables and behaviour. No drift found there.

## Review fixes (PR #184)

The first review asked for one production procedure and for the issue to stay open; it also suggested a
warning for paused subscriptions.

- **One production procedure.** README, design.md (rollout step 2) and task 4.3 now say: after the merge
  is deployed, from `/opt/metroisjustabus`, `make demo-seed ARGS=--dry-run`, then `make demo-seed`. The
  separate-checkout and no-`make` variants are gone.
- **`python3` in the make target.** The target ran `python`, which servers such as the VM usually lack.
  It now runs `$(DEMO_PYTHON)`, default `python3`, overridable (`make demo-seed DEMO_PYTHON=python`).
- **Paused subscriptions.** A paused subscription answers `409 SUBSCRIPTION_ALREADY_EXISTS` like an
  active one, so the seed reported it as `exists` and the indirect-matching demo could silently stop. The
  seed now reads the passenger's subscriptions in both modes and reports a paused one as `warning`
  ("paused; not resumed"), without resuming it, as TD-006 does for lines. Its create is no longer sent, so
  a second run makes one `GET` instead of two `409` creates.
- **`Closes #148` changed to `Refs #148`** in the PR, so the issue stays open until 4.3 is recorded.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| A paused subscription is warned and not resumed, in the real run and the dry run; an active one is kept without a create | `python -m pytest tests/test_demo_seed.py -q` | 0 | PASS, 46 tests, including `test_nfr_dep_03_paused_subscription_is_warned_not_resumed[False/True]` and the updated `test_nfr_dep_03_existing_subscription_is_kept` |
| The target loads the env file and runs `python3` | `make -n demo-seed ARGS=--dry-run` | 0 | PASS: `set -a; . "<absolute .env>"; set +a; python3 -m infra.demo.seed --dry-run` |
| Against the local stack seeded in 4.1, the dry run and a real run still create nothing | `make demo-seed ARGS=--dry-run`, then `make demo-seed` | 0, 0 | PASS: `0 would create, 32 exists, 0 would publish, 8 skipped, 1 would replace, 0 warning`, then `0 created, 32 exists, 0 published, 8 skipped, 1 replaced, 0 warning` |
| On the local stack, a paused subscription is warned and stays paused | A scratch script pauses the passenger's stop subscription through `PATCH /api/notification/api/v1/subscriptions/{id}`, then `make demo-seed`, then the script resumes it | 0 | PASS: `warning subscription to stop "Market Hall": paused; not resumed`, `0 created, 31 exists, ..., 1 warning`; the subscription read paused after the run, and active again after the resume |
| Unit tests, lint and compose render | `make validate` | 0 | PASS: 1420 passed, 734 deselected (integration); ruff clean; compose renders |

## Findings for the production run

- Publishing the eight schedules writes about 9,300 `core.trip.scheduled` events. Locally, core's
  outbox drained them into ticketing in about two and a half minutes (02:13 to 02:16 UTC), about 70
  events per second, with ticketing's queue never holding ready messages. The operator should expect
  the broker dashboard to show the drain for a few minutes after the run (README, "Demo data").
- The seed itself finished in 21 s locally.

## Process record

Claude Code (Opus 5.5) implemented the change with `/opsx:apply` from the planning artifacts. A human
reviews the PR. Rework during implementation, each caught by a test or a run before it was recorded:

- Two test assertions expected 31 entities as `exists` on a second run, while the plan gives 32 (22
  stops, 4 lines, 3 ticket types, the passenger and 2 subscriptions). The tests were wrong, not the
  code.
- The past-midnight test first expected 24:29 for both line 20 schedules. The weekend schedule gives
  24:24, as its departures in the design's table do. The test now checks each schedule's value.
- The first make-target smoke run showed `Stopped:` before the correlation id when output was piped.
  `main` now flushes stdout before it writes the error, so captured production output keeps its order.
