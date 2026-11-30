# Review: add-core-schema-and-contracts

Evidence log written during `/opsx:apply`. Each entry records the claim, the command that was actually run in
the implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and
the follow-up that closes them.

Session environment: the first part of the implementing session ran in a sandbox with no container runtime,
so container-dependent claims were first recorded as DEFERRED. A later session on the same branch (2026-11-28)
had Docker 29.1.3 with Compose 2.40.3 and ran them; see "Container-backed verification" below. Python 3.12.14
in a venv installed from `core/requirements.txt`, as in CI.

## Evidence

### 1.1 ADR-003 database migrations

- Claim: `docs/adr/003-database-migrations.md` has Status (Proposed), Date, Context, Decision, Consequences
  and Alternatives, and each rejection reason matches TD-015.
- Command: section grep plus a script that searches each `Rejected:` reason (whitespace and case normalised)
  in `design.md`.
- Exit code: 0
- Verdict: PASS

### 1.2 ADR-004 token signing

- Claim: `docs/adr/004-token-signing.md` has the same sections with Status Proposed, and each rejection reason
  matches TD-011.
- Command: same check as 1.1.
- Exit code: 0
- Verdict: PASS

### 3.1 Contract tests validate documents and examples

- Claim: `tests/test_contracts.py` validates every document in `contracts/` (OpenAPI with
  openapi-spec-validator, JSON Schema against the 2020-12 meta-schema, every `$ref` resolves) and every example
  against the schema it illustrates; a failure names the document and the example.
- Command: `python -m pytest -q tests/test_contracts.py` (115 passed). Then, with a deliberately broken
  example (`capacity: 0` in the first example of `contracts/schemas/trip-v1.schema.json`):
  `python -m pytest -q tests/test_contracts.py -k examples_validate`, which failed with
  `test_nfr_com_03_contract_examples_validate[contracts/schemas/trip-v1.schema.json::/examples/0]`. The same
  failure appeared for a non-UTC `scheduled_at` (`+01:00`), and an unresolvable `$ref` in an event schema made
  `test_nfr_com_03_contract_documents_are_valid[contracts/events/core.trip.updated-v1.schema.json]` fail. All
  files were restored and the suite passed again.
- Exit code: 0 (clean run); 1 (each deliberately broken run, as intended)
- Verdict: PASS
- Note: `rfc3339-validator` is pinned next to `jsonschema`, because without it jsonschema skips `date-time`
  format checks silently.

### 3.2-3.8 Shared schemas, core-v1.yaml, event schemas and token schema

- Claim: Error, Trip (past-midnight `2026-10-24`/`24:35` and DST `2026-10-25` examples), Stop, Line, Schedule
  summary, Disruption and account-deleted schemas exist under `contracts/schemas/`; `core-v1.yaml` is OpenAPI
  3.1.0 with the trip endpoints (no security, shared Trip and Error schemas, `/internal/v1/` removed), the
  public and passenger endpoints, and the staff endpoints with `401 AUTHENTICATION_REQUIRED` and
  `403 FORBIDDEN`; all 20 TD-012 event types have a schema with `x-consumers` per TD-013 and one example; the
  token schema matches ADR-004.
- Command: `python -m pytest -q tests/test_contracts.py -k "sec_01 or errors_use_shared_shape or every_event_type
  or trip_events_share or login" -v` (8 passed), covering
  `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases`, `test_nfr_com_03_errors_use_shared_shape`,
  `test_nfr_com_03_every_event_type_has_schema`, `test_nfr_com_03_trip_events_share_trip_schema`,
  `test_nfr_sec_01_token_claims_accept_valid_claims`,
  `test_nfr_sec_01_token_claims_reject_personal_data_and_unknown_role` and
  `test_nfr_sec_01_token_schema_matches_adr_004`.
- Exit code: 0
- Verdict: PASS

### 3.9 contracts/README.md

- Claim: the README describes layout, versioning rule and queue bindings, and every file and event type it
  names exists.
- Command: script that extracts every `openapi/`, `schemas/`, `events/`, `tokens/` path and every `core.*.*`
  event type from the README and checks the files exist.
- Exit code: 0 (16 paths named, none missing)
- Verdict: PASS

### 6.1 Backfill reads the public trip endpoint

- Claim: `ticketing/backfill.py` requests `GET /api/v1/trips/{trip_id}` with `X-Correlation-Id`, retries only
  dependency failures (no answer, timeout, 5xx; 250 ms per attempt, 3 attempts, 50 ms and 100 ms backoff) and
  raises a distinct `TripNotFound` on `404 TRIP_NOT_FOUND` without retrying. Other 4xx answers fail at once as
  `DependencyUnavailable`.
- Command: `python -m pytest -q ticketing/tests tests/test_foundation.py` (12 passed), including
  `test_nfr_com_05_backfill_requests_public_trip_endpoint` (local stub server checks path and header),
  `test_nfr_com_05_backfill_trip_not_found_is_not_retried` (one request, no pause),
  `test_nfr_com_05_backfill_retries_dependency_failures_with_backoff` (three requests, injected pauses
  `[0.05, 0.1]`) and the existing `test_core_backfill_retries_and_returns_dependency_error`.
- Exit code: 0
- Verdict: PASS

### 8.1 Token keys come from configuration

- Claim: only core receives `JWT_PRIVATE_KEY`, ticketing and notification receive `JWT_PUBLIC_KEY`,
  `.env.example` holds placeholders, no service fetches a key from core, and `make dev-keys` writes a local
  RS256 pair into the git-ignored `.env`.
- Command: `python -m pytest -q tests/test_deployment_config.py` (2 passed, including
  `test_nfr_arc_04_jwt_keys_come_from_configuration`); `make dev-keys` (exit 0), then `openssl pkey -check` on
  the written private key (valid), a check that the written public key equals the one derived from the private
  key (true), `git check-ignore -v .env` (ignored by `.gitignore:2`) and file mode 600.
- Exit code: 0
- Verdict: PASS

### 5.1 Core database unavailable returns 503

- Claim: core opens its database from `CORE_DATABASE_URL` with a connect timeout (2 s, the libpq minimum) and a
  statement timeout (150 ms), and maps connection and timeout failures to `503 DEPENDENCY_UNAVAILABLE` in the
  shared error shape, for both trip endpoints.
- Command: `python -m pytest -q core/tests` (24 passed), including
  `test_nfr_com_05_core_database_unavailable_returns_503` (refused connection on `127.0.0.1:1`; body validated
  against the 503 response of `core-v1.yaml`) and `test_nfr_com_05_core_database_connection_has_timeouts`.
- Exit code: 0
- Verdict: PASS
- Note: libpq cannot connect-time-out below 2 s, which is longer than the 200 ms consultation budget. A
  refused connection fails at once; a black-holed database host makes core answer 503 only after 2 s, by which
  time ticketing's 250 ms attempt has already given up. Ticketing's outcome is unchanged
  (`DependencyUnavailable`); a connection pool with a faster health check would close the gap if needed.

### 7.1 Queue bindings follow the event contracts

- Claim: `core/messaging.py` declares the topology in `declare_topology()`, binds each queue to the explicit
  event types of its `x-consumers` lists, never binds `#`, and removes a leftover `#` binding.
- Command: `python -m pytest -q tests/test_event_routing.py` (3 passed):
  `test_nfr_com_03_queue_bindings_match_event_contracts` compares `QUEUE_BINDINGS` and the recorded
  `queue_bind` calls with the bindings derived from `contracts/events/*.schema.json`; two more tests check that a
  `404` on removing a missing `#` binding is ignored and other broker errors propagate.
- Exit code: 0
- Verdict: PASS

### Whole local suite, lint and OpenSpec

- Command: `python -m pytest -q -m "not integration"` (159 passed);
  `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra` (all checks
  passed); `openspec validate add-core-schema-and-contracts --strict` (valid); fresh Python 3.12 venvs with
  `pip install -r <component>/requirements.txt` for core, ticketing and notification (exit 0, `pip check`
  clean, `yoyo --help` runs); `python -m pytest -q` in the fresh core venv (157 passed, 56 integration tests
  skipped). The 159 vs 157 difference is the two unbind tests added after that run.
- Exit code: 0
- Verdict: PASS

### Checks that ran without containers but are not the task's own verification

- All 22 migration and rollback files parse with the PostgreSQL 17 parser (`pglast` 7.25, PostgreSQL 17.7
  grammar). This proves syntax only, not types, operators, privileges or constraint behaviour.
- yoyo 9.0.0 loads every migration directory, pairs every `NNN_name.rollback.sql` and finds no directives in
  the leading comments (all migrations transactional, no `depends`). yoyo pairs rollback statements in reverse
  and runs rollback steps in reverse, so each rollback file executes in the order it is written.
- `docker-compose.yml` validates against the compose-spec JSON Schema, and every `${VAR}` it uses is defined
  in `.env.example` (15 variables). This stands in for, but does not replace, `docker compose config`.
- `CI=true python -m pytest -m integration tests/integration` without `TEST_POSTGRES_URL` fails (16 errors,
  exit 1); without `CI` the same tests are skipped (exit 0). This is the second half of task 2.5.
- `grep -rn internal/v1` outside `openspec/` finds nothing (exit 1); only planning documents mention the old
  path. This is the grep part of task 6.2.

## Container-backed verification

### make validate

- Claim: unit and contract tests, ruff and `docker compose --env-file .env.example config` pass.
- Command: `make validate`
- Exit code: 0 (159 passed, 56 integration tests deselected; ruff all checks passed; compose config rendered)
- Verdict: PASS

### make test-integration (2.1, 2.2, 2.3, 2.5, 2.6, 4.1-4.6, 5.2-5.4, 6.2, 7.2)

- Claim: every integration test passes against throwaway `postgres:17-alpine` and `rabbitmq:4-alpine`
  containers, which the target starts and removes.
- Command: `make test-integration`
- Exit code: 0 (56 passed: `tests/integration/test_migrations.py` 19, `core/tests/integration/test_core_schema.py`
  23, `core/tests/integration/test_event_routing.py` 5, `core/tests/integration/test_trip_endpoints.py` 8,
  `ticketing/tests/integration/test_core_trip_contract.py` 1). Ran green twice, the second time after the test
  fix below.
- Verdict: PASS for 2.1 (yoyo applies through `postgresql+psycopg://`), 2.2 (rollback then apply leaves the
  same schema, all backends), 2.3, 2.5 (harness test green; the CI=true half passed earlier), 2.6 (all four
  tests, all three backends), 4.1-4.6, 5.2, 5.3, 5.4, 6.2 and 7.2.
- Observation: the very first run exited 2 with "RabbitMQ did not become ready" right after pulling
  `rabbitmq:4-alpine` for the first time. The probe and container worked when started by hand (boot in about
  2 s), and every later run passed. Not reproduced; if it recurs in CI or on a laptop, give the readiness loop
  more time.

### Do the integration tests catch what they claim? (mutation check)

Each mutation was applied to one file, the named test was run against a throwaway PostgreSQL on port 56432,
and the file was restored (checked afterwards).

| Mutation | Test | Result |
|----------|------|--------|
| drop the `lower(email)` unique index | `test_nfr_arc_04_duplicate_account_email_rejected` | failed (caught) |
| exclusion constraint without `days_of_week` | `test_nfr_arc_04_overlapping_schedules_with_equal_priority_rejected` | failed (caught) |
| remove the exclusion constraint | the two `overlapping` tests | both failed (caught) |
| drop the default privileges for `core_app` | `test_nfr_arc_04_application_user_can_use_core_tables` | failed (caught) |
| `006_trips.rollback.sql` renames instead of dropping | `test_nfr_dep_08_core_migrations_roll_back_cleanly` | failed (caught) |
| keyset cursor without the `trip_id` tie-break | `test_nfr_com_03_trips_updated_since_returned_exactly_once` | **passed at first (missed)**; caught after the fix below |
| stops not ordered in SQL and in the service | `test_nfr_com_03_trip_found_without_authentication` | failed (caught); removing only one of the two orderings is harmless, because the other still holds |

- Fix: the `updated_since` test seeded only two trips with equal `updated_at`, and they never spanned a page
  boundary, so a cursor that dropped `trip_id` still passed. It now seeds three equal instants with `limit` 2,
  so the first page ends inside the group. The unmutated test passes and the mutation fails.
- Verdict: PASS

### make compose-up from empty volumes (9.1, 2.4)

- Claim: from empty volumes every migrate service exits 0, every backend becomes healthy, and its health and
  version probes succeed.
- Command: `make compose-up` with no existing `metroisjustabus_*` volumes or containers; then
  `docker compose --env-file .env.example ps -a --format '{{.State}} {{.ExitCode}}' <service>` per migrate
  service, the `curl` probes of the CI step, and `curl` on the live trip endpoints.
- Exit code: 0. `core-migrate`, `ticketing-migrate` and `notification-migrate`: `exited 0`. Health and version
  probes of core, ticketing and notification succeeded; web served `/`. `GET /api/v1/trips` 200
  `{"items":[],"next_cursor":null}`; an unknown UUID gave 404 `TRIP_NOT_FOUND`; `nope` gave 400 `VALIDATION_ERROR`.
  The deployed core connects as `core_app`, and `CREATE TABLE` as `core_app` gave
  `permission denied for schema public`. The roles `core_app` etc. were created by the init script.
- Verdict: PASS

### Broken migration stops the backend (2.4, manual run)

- Claim: a failed migration makes the migrate service exit non-zero, leaves no partial result, and the
  dependent backend does not start.
- Command: added a temporary `core/migrations/999_broken_probe.sql` (`CREATE TABLE broken_probe ...;
  SELECT 1 / 0;`), `docker compose --env-file .env.example down -v`, `docker compose --env-file .env.example
  up --build -d`.
- Exit code: 1 (`service "core-migrate" didn't complete successfully: exit 1`). `core-migrate` `exited 1`
  with `psycopg.errors.DivisionByZero`. `core`, `ticketing` and `web` stayed `created` (never started).
  `notification` and the other migrate services ran normally. `to_regclass('broken_probe')` was NULL, and the
  seven good migrations stayed applied.
- Cleanup: the file was removed, the core images were rebuilt (checked: no `broken` migration in the image), and
  the topology was taken down with `down -v`.
- Verdict: PASS

### README "Running migrations" commands (2.8)

- Command: `docker compose --env-file .env.example down -v` and `... up --build -d` (via the runs above),
  `... ps -a core-migrate ticketing-migrate notification-migrate`, `... logs core-migrate`,
  `... run --rm core-migrate`, `make test-integration`, `make dev-keys` (earlier).
- Exit code: 0 for each. After `run --rm core-migrate`, `_yoyo_log` held 7 apply rows for 7 distinct
  migrations, so nothing was applied twice.
- Verdict: PASS

### Database container restarts (spec scenario)

- Command: inserted a stop as the migration user, `docker compose ... restart core-db`, waited for
  `pg_isready`, then counted the row (1) and deleted it.
- Verdict: PASS

### Pull request pipeline (2.7)

- Claim: the pull request's pipeline runs the integration tests against its PostgreSQL and RabbitMQ service
  containers and passes the deployment check that every migrate service exited with code 0.
- Command: CI run https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/46166900109 on PR #72 (commit
  a1f082f), checked with `gh pr checks 72` and `gh run view 46166900109 --log`.
- Exit code: 0. All four jobs passed. "Backend Quality & Tests" collected 215 tests and passed all 215 (none
  skipped, so the 56 integration tests ran; with `CI=true` a missing URL would have failed them). "Container
  Build & Development Deployment" printed `core-migrate: exited 0`, `ticketing-migrate: exited 0`,
  `notification-migrate: exited 0`, then "All development deployment probes succeeded!".
- Verdict: PASS

## Deferred

Nothing in the task list is deferred. NFR-SEC-01 enforcement is deferred to FEAT-CORE-02 (see below).

## NFR-SEC-01: partly delivered

This change delivers the token contract (`contracts/tokens/access-token-v1.schema.json`, ADR-004), the bearer
security scheme on every account-specific and staff endpoint with declared `401 AUTHENTICATION_REQUIRED` and
`403 FORBIDDEN` responses, and the key configuration (`JWT_PRIVATE_KEY` for core only, `JWT_PUBLIC_KEY` for
ticketing and notification, `make dev-keys`). No endpoint enforces authentication yet: the only implemented
endpoints are the public trip endpoints. Enforcement is deferred to FEAT-CORE-02 (issue #49). Verdict for
NFR-SEC-01 in this change: DEFERRED (enforcement), PASS (contract and configuration).

## Points for human review

Choices made during implementation that the planning artifacts did not fix:

- **Contract details invented for not-yet-implemented endpoints.** The owning features may change them
  before implementing. Error codes: `EMAIL_ALREADY_REGISTERED`, `LINE_CODE_TAKEN`, `STOP_NOT_ACTIVE`,
  `SCHEDULE_CONFLICT`, `SCHEDULE_STATE_INVALID`, `INVALID_SCHEDULE`, `INVALID_DISRUPTION_SCOPE`,
  `DISRUPTION_CLOSED`, plus `STOP_NOT_FOUND`, `LINE_NOT_FOUND`, `SCHEDULE_NOT_FOUND`, `DISRUPTION_NOT_FOUND`.
  State changes are noun sub-resources (`POST .../deactivation`, `/publication`, `/withdrawal`,
  `/resolution`), capacity override is `PUT /api/v1/admin/trips/{trip_id}/capacity`, and the staff role is
  expressed as `security: [{bearerAuth: [staff]}]` (OpenAPI 3.1 allows role names for non-OAuth schemes).
- **Schema details beyond TD-005 to TD-010.** Unique `lines.code`; optional stop latitude and longitude;
  account checks that active rows have email and password hash and anonymised rows have none; composite
  foreign keys that keep a trip's line, schedule and template consistent; `disruptions.ends_at` nullable
  (open-ended until resolved).
- **Keyset paging and concurrent writers.** Ordering by `(updated_at, trip_id)` returns every trip exactly
  once for writes that commit in `updated_at` order, as the tests seed them. If two transactions commit out of
  order, a client paging with `updated_since` could skip the trip with the earlier `updated_at`. FEAT-CORE-04
  and FEAT-CORE-07, which write trips, should either serialise trip updates or have ticketing catch up with a
  small overlap window (deduplication on `updated_at` makes overlap harmless).
- **Supporting changes outside the task list.** `rfc3339-validator` pinned (see 3.1). `platform_common.retry`
  gained `retry_on` and an injectable `sleep`. Core's image now runs `python -m core.app` with `/app` on
  `PYTHONPATH`, so modules import as `core.*`. The publisher uses publisher confirms and declares the topology
  once before its first publish. Event schemas carry `x-queues` next to `x-consumers`. Test helpers live in a
  new top-level `testsupport/` package, wired in through a root `conftest.py`. `make test` and `make validate`
  now exclude integration tests.
- **Task wording.** `yoyo rollback --batch` refuses to run without `--revision` or `--all`; the harness and
  README use `--all`.
- **Planning assumptions** (top of tasks.md): implemented as stated. Fixed role names `core_app`,
  `ticketing_app` and `notification_app`; shared schemas under `contracts/schemas/`; `core-v1.yaml` on OpenAPI
  3.1.0; no JWT library added. Retention defaults of TD-016 are documented only; nothing in this change purges.
