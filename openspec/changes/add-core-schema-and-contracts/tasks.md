# Tasks

Assumptions recorded while planning (confirm in review):

- Integration tests run against real PostgreSQL 17 and RabbitMQ 4 containers: GitHub Actions service containers in
  CI, and throwaway containers started by `make test-integration` locally. Tests reach them through
  `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL`; with `CI=true` a missing URL fails the run instead of skipping.
- The application database roles have fixed names (`core_app`, `ticketing_app`, `notification_app`) so that
  migrations can grant to them; only their passwords come from configuration.
- The Trip, Stop, Line, Schedule, Disruption and Error schemas live once under `contracts/schemas/` and are
  referenced by both `core-v1.yaml` and the event schemas. `core-v1.yaml` moves from OpenAPI 3.0.3 to 3.1.0 so that
  it can reference JSON Schema 2020-12 files directly. This is a document format change, not an API version change.
- No JWT library is added to core yet: nothing in this change signs or verifies tokens. FEAT-CORE-02 adds it.

## 1. Architecture decisions

- [x] 1.1 Write `docs/adr/003-database-migrations.md` in the format of ADR-001 and ADR-002 (Status, Date, Context,
  Decision, Consequences) plus an Alternatives section, with `Status: Proposed`. Context: no migration runner exists,
  and three backends each own a database. Decision: yoyo-migrations with plain SQL files and rollback files; a
  separate one-off migrate service per backend that runs before the app starts; separate migration and application
  database users. Consequences: docker-compose and pipeline changes; development volumes must be reset once; the
  ticketing and notification owners must agree. Alternatives: own runner in `platform_common`, Alembic, migrating at
  container start, each with its rejection reason as stated in TD-015; verify that every section is present and that
  each rejection reason matches TD-015. (Refs: NFR-DEP-08, TD-015)
- [x] 1.2 Write `docs/adr/004-token-signing.md` in the same format, with `Status: Proposed`. Context: core issues
  JWTs; every backend verifies tokens itself; notification must never call core. Decision: RS256 key pair; private
  key in core only; public key supplied through environment configuration; claims contract in `contracts/`.
  Consequences: key generation and injection per environment; tokens cannot be revoked before expiry (30-minute
  lifetime). Alternatives: HS256 shared secret, JWKS endpoint on core, each with its rejection reason as stated in
  TD-011; verify that every section is present and that each rejection reason matches TD-011.
  (Refs: NFR-SEC-01, TD-011)

## 2. Migration runner and migrate step

- [x] 2.1 Pin `yoyo-migrations` in `core/requirements.txt`, `ticketing/requirements.txt` and
  `notification/requirements.txt`, and fix the database URL scheme for psycopg 3 (`postgresql+psycopg://`); verify
  that `yoyo apply --batch` applies each backend's `001_foundation.sql` to a throwaway `postgres:17-alpine` database.
  (Refs: NFR-DEP-08, TD-015)
- [x] 2.2 Add `001_foundation.rollback.sql` for each backend without editing `001_foundation.sql`; verify that
  `yoyo rollback --batch` followed by `yoyo apply --batch` leaves the same tables. (Refs: NFR-DEP-08, TD-015)
- [x] 2.3 Add `infra/postgres/create-app-user.sh`, mounted into `/docker-entrypoint-initdb.d` of `core-db`,
  `ticketing-db` and `notification-db`, which creates the component's application role from environment variables;
  add `002_application_privileges.sql` and its rollback per backend, granting data rights on existing tables, default
  privileges for future tables, and no DDL rights; verify with
  `test_nfr_arc_04_application_user_cannot_change_schema` (create, alter and drop rejected; select, insert, update
  and delete on own tables succeed). (Refs: NFR-ARC-04, NFR-DEP-03, TD-015)
- [x] 2.4 Add `core-migrate`, `ticketing-migrate` and `notification-migrate` one-off services to `docker-compose.yml`,
  each using its backend's image with the `yoyo apply --batch` command and `<COMPONENT>_MIGRATION_DATABASE_URL`;
  make each backend depend on its migrate service with `condition: service_completed_successfully` and connect with
  its application role; add the migration URLs and application role passwords to `.env.example`; verify with
  `docker compose --env-file .env.example config`, with `test_nfr_dep_08_backend_waits_for_successful_migration`
  (parses `docker-compose.yml`), and by a manual run with a deliberately broken migration in which the backend does
  not start, recorded in `review.md`. (Refs: NFR-DEP-08, NFR-DEP-03, TD-015)
- [x] 2.5 Add the integration test harness: pytest marker `integration`, a fixture that creates a fresh database per
  test on `TEST_POSTGRES_URL` (including the application role) and applies a backend's migrations, and a
  `make test-integration` target that starts and removes the throwaway containers; verify that `make test-integration`
  runs a trivial integration test green and that the run fails when `CI=true` and `TEST_POSTGRES_URL` is unset.
  (Refs: NFR-DEP-08, NFR-ARC-04)
- [x] 2.6 Add migration integration tests `test_nfr_dep_08_migrations_apply_to_empty_database`,
  `test_nfr_dep_08_applied_migrations_are_not_reapplied` (schema and rows unchanged),
  `test_nfr_dep_08_failed_migration_leaves_no_partial_result` (non-zero exit, temporary broken migration directory)
  and `test_nfr_dep_08_concurrent_migration_runs_apply_once` (two runs started together); verify they pass for core,
  ticketing and notification. (Refs: NFR-DEP-08, NFR-REL-04, TD-015)
- [ ] 2.7 Update `.github/workflows/ci-cd.yml`: give the test job PostgreSQL and RabbitMQ service containers and the
  `TEST_*` variables, and make the deployment check assert that each migrate service exited with code 0
  (`docker compose ps -a`); verify that the pull request's pipeline runs the integration tests and passes the
  deployment check. (Refs: NFR-DEP-08, NFR-DEP-03, TD-015)
- [x] 2.8 Add a "Running migrations" section to `README.md`, including the one-time `docker compose down -v` needed
  after this change; verify that the documented commands run as written. (Refs: NFR-DEP-08, TD-015)

## 3. Contracts

- [x] 3.1 Pin `jsonschema`, `openapi-spec-validator` and `PyYAML` in `core/requirements.txt` and replace
  `tests/test_contracts.py` with tests that validate every document in `contracts/` and every example against the
  schema it illustrates, naming the document and example on failure; verify with
  `test_nfr_com_03_contract_documents_are_valid` and `test_nfr_com_03_contract_examples_validate`, including once
  with a deliberately broken example that makes the second test fail. (Refs: NFR-COM-03, TD-001)
- [x] 3.2 Add `contracts/schemas/` with the Error schema (`error.code`, `error.message`, `error.correlation_id`) and
  the Trip snapshot schema of TD-012 (`local_time` pattern `00:00` to `47:59`, UTC `date-time` instants,
  `x-consumers: [ticketing, web]`), with examples of a trip past midnight (`2026-10-24`, `24:35`) and of a trip on
  the daylight-saving change day `2026-10-25`; verify with the contract tests from 3.1. (Refs: NFR-COM-03, TD-006,
  TD-012, TD-014)
- [x] 3.3 Add the Stop, Line (with stop sequence), Schedule summary and Disruption (with expanded `line_ids`,
  `stop_ids`, `trip_ids`) schemas to `contracts/schemas/`, with examples; verify with the contract tests from 3.1.
  (Refs: NFR-COM-03, TD-004, TD-005, TD-008, TD-012)
- [x] 3.4 Move `contracts/openapi/core-v1.yaml` to OpenAPI 3.1.0 and replace `/internal/v1/trips/{trip_id}` with
  `GET /api/v1/trips/{trip_id}` (`200`, `400 VALIDATION_ERROR`, `404 TRIP_NOT_FOUND`, `503 DEPENDENCY_UNAVAILABLE`)
  and `GET /api/v1/trips` (`line_id`, `service_day_from`, `service_day_to`, `updated_since`, `cursor`, `limit` with
  default 100 and maximum 500, order by `updated_at` then `trip_id`), both without security and referencing the
  shared Trip and Error schemas; verify with the contract tests from 3.1. (Refs: NFR-COM-03, NFR-COM-01, TD-014)
- [x] 3.5 Add the public and passenger endpoints to `core-v1.yaml`: `POST /api/v1/sessions` (`401
  INVALID_CREDENTIALS`), account registration and the account's own profile and deletion, stops, lines,
  `GET /api/v1/lines/{line_id}/timetable?date=`, `GET /api/v1/stops/{stop_id}/departures` and the public disruption
  list filtered by line or stop, with the bearer security scheme and `401 AUTHENTICATION_REQUIRED` on account
  endpoints; verify with the contract tests from 3.1. (Refs: NFR-COM-03, NFR-SEC-01, TD-007, TD-010, TD-011)
- [x] 3.6 Add the staff endpoints under `/api/v1/admin/` to `core-v1.yaml`: stops and lines (including
  `422 STOP_IN_USE`), schedules (create, publish, withdraw), trip capacity override, disruptions (register, update,
  resolve, withdraw) and `POST /api/v1/admin/disruptions/preview`, whose description states that it has no side
  effects; each requires role `staff` and declares `401 AUTHENTICATION_REQUIRED` and `403 FORBIDDEN`; verify with
  `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases` and `test_nfr_com_03_errors_use_shared_shape`.
  (Refs: NFR-COM-03, NFR-SEC-01, TD-004, TD-005, TD-008, TD-009)
- [x] 3.7 Add one schema per event type of the TD-012 catalogue to `contracts/events/`, each combining the unchanged
  envelope `core-event-v1.schema.json` with a constant `event_type`, its `data` schema from `contracts/schemas/` and
  an `x-consumers` list following TD-013, with one example each; verify with
  `test_nfr_com_03_every_event_type_has_schema` and `test_nfr_com_03_trip_events_share_trip_schema`.
  (Refs: NFR-COM-03, NFR-COM-02, TD-012, TD-013)
- [x] 3.8 Add `contracts/tokens/access-token-v1.schema.json` (RS256, `iss` `core`, `aud` `metroisjustabus`, 30-minute
  lifetime described; `role` limited to `passenger` and `staff`; no additional properties) with a valid example;
  verify with `test_nfr_sec_01_token_claims_accept_valid_claims` and
  `test_nfr_sec_01_token_claims_reject_personal_data_and_unknown_role`, and that the schema matches the Decision of
  ADR-004. (Refs: NFR-COM-03, NFR-SEC-01, TD-011)
- [x] 3.9 Add `contracts/README.md` describing the folder layout, the versioning rule (optional field keeps the
  version, any other change bumps it) and the queue bindings per event type; verify that every file it names exists.
  (Refs: NFR-COM-03, NFR-ARC-05, TD-012, TD-013)

## 4. Core schema migrations

- [x] 4.1 Add `core/migrations/003_accounts.sql` and its rollback (TD-010 columns, unique index on `lower(email)`,
  role check); verify with `test_nfr_arc_04_duplicate_account_email_rejected` and
  `test_nfr_arc_04_unknown_account_role_rejected`. (Refs: NFR-ARC-04, NFR-DEP-08, TD-010)
- [x] 4.2 Add `core/migrations/004_network.sql` and its rollback: `stops`, `lines` and `line_stops` with columns
  matching the Stop and Line schemas from 3.3, active or deactivated state, and a unique sequence per line; verify
  that the migration integration tests from 2.6 still pass. (Refs: NFR-ARC-04, NFR-DEP-08, TD-005)
- [x] 4.3 Add `core/migrations/005_schedules.sql` and its rollback: extensions `btree_gist` and `intarray`,
  `schedules` (status, `days_of_week int[]`, window check of TD-003, priority, outdated flag), `schedule_stops`,
  `schedule_trips` (capacity check) and template stop times (`local_minutes` check), plus the exclusion constraint of
  TD-004 on published schedules; verify with `test_nfr_arc_04_overlapping_schedules_with_equal_priority_rejected`
  (priority 1 and weekend-only variants accepted), `test_nfr_arc_04_concurrent_overlapping_publication_one_commits`,
  `test_nfr_arc_04_invalid_schedule_window_rejected`, `test_nfr_arc_04_template_stop_time_out_of_range_rejected` and
  `test_nfr_arc_04_template_capacity_not_positive_rejected`. (Refs: NFR-ARC-04, NFR-DEP-08, TD-003, TD-004, TD-005,
  TD-006, TD-009)
- [x] 4.4 Add `core/migrations/006_trips.sql` and its rollback: `trips` (random UUID, `service_day`, status
  `scheduled`, `cancelled` or `withdrawn`, capacity check, `updated_at`, `UNIQUE (schedule_trip_id, service_day)`,
  index on `(updated_at, id)`) and `trip_stop_times` (`local_minutes` check, `scheduled_at`, `expected_at`,
  `not_served`, `alternative_stop_id`); verify with `test_nfr_arc_04_duplicate_trip_for_template_and_day_rejected`,
  `test_nfr_arc_04_trip_stop_time_out_of_range_rejected` and `test_nfr_arc_04_trip_capacity_not_positive_rejected`.
  (Refs: NFR-ARC-04, NFR-DEP-08, TD-002, TD-006, TD-009)
- [x] 4.5 Add `core/migrations/007_disruptions.sql` and its rollback: `disruptions` with the delay-field check and
  the scope tables `disruption_lines`, `disruption_stops` and `disruption_trips` with composite primary keys and
  foreign keys on both sides; verify with `test_nfr_arc_04_incomplete_delay_disruption_rejected` and
  `test_nfr_arc_04_duplicate_disruption_scope_entry_rejected`. (Refs: NFR-ARC-04, NFR-DEP-08, TD-008)
- [x] 4.6 Verify the complete core schema with `test_nfr_dep_08_core_migrations_roll_back_cleanly` (apply all,
  roll back all, apply again) and `test_nfr_arc_04_application_user_can_use_core_tables` (default privileges reach
  every table from 003 to 007). (Refs: NFR-DEP-08, NFR-ARC-04, TD-015, TD-016)

## 5. Core trip read endpoints

- [x] 5.1 Add core database access from `CORE_DATABASE_URL` with a connect timeout and a statement timeout, mapping
  connection and timeout failures to `503 DEPENDENCY_UNAVAILABLE` in the shared error shape; verify with
  `test_nfr_com_05_core_database_unavailable_returns_503` (unreachable database URL). (Refs: NFR-COM-05,
  NFR-COM-01, TD-014)
- [x] 5.2 Implement `GET /api/v1/trips/{trip_id}` as handler, service and repository, returning the Trip snapshot
  with stops ordered by `sequence`; verify with `test_nfr_com_03_trip_found_without_authentication`,
  `test_nfr_com_03_trip_not_found_returns_404`, `test_nfr_com_03_malformed_trip_id_returns_400`,
  `test_nfr_dat_03_trip_past_midnight_reports_service_day_and_utc` and
  `test_nfr_dat_03_trip_on_dst_change_day_reports_stored_utc_instants`, using seeded rows. (Refs: NFR-COM-03,
  NFR-COM-01, TD-006, TD-014)
- [x] 5.3 Implement `GET /api/v1/trips` with the filters of 3.4 and an opaque keyset cursor on `(updated_at,
  trip_id)`; verify with `test_nfr_com_03_trips_filtered_by_line_and_service_days`,
  `test_nfr_com_03_trips_updated_since_returned_exactly_once`,
  `test_nfr_com_03_trip_updated_while_paging_reappears_without_skips` and
  `test_nfr_com_03_invalid_cursor_or_date_returns_400`. (Refs: NFR-COM-03, NFR-COM-01, TD-014)
- [x] 5.4 Add `test_nfr_com_03_trip_endpoints_match_contract`, which validates live responses of both endpoints,
  including errors, against `core-v1.yaml`; verify it passes. (Refs: NFR-COM-03, TD-001, TD-014)

## 6. Ticketing backfill

- [x] 6.1 Change `ticketing/backfill.py` to request `GET /api/v1/trips/{trip_id}`, retry only dependency failures
  (250 ms per attempt, 3 attempts, 50 ms and 100 ms backoff) and raise a distinct `TripNotFound` without retrying on
  `404 TRIP_NOT_FOUND`; verify with `test_nfr_com_05_backfill_requests_public_trip_endpoint` (local stub server
  checks path and `X-Correlation-Id`), `test_nfr_com_05_backfill_trip_not_found_is_not_retried` and the existing
  dependency-unavailable test. (Refs: NFR-COM-05, TD-014)
- [x] 6.2 Add a ticketing function that reads a Trip snapshot into the `trip_read_model` row (`trip_id`, `payload`,
  `source_occurred_at` from `updated_at`) and the consumer contract test
  `test_nfr_com_03_ticketing_parses_core_trip_response`, which feeds a real response from core's trip endpoint over
  seeded rows through it; verify both pass and that `grep -r internal/v1` finds no code or contract use.
  (Refs: NFR-COM-03, NFR-COM-05, TD-012, TD-014)

## 7. Per-consumer event routing

- [x] 7.1 Change `core/messaging.py` to declare the topology in its own method, bind each queue to the explicit event
  types of its `x-consumers` lists and remove any catch-all `#` binding; verify with
  `test_nfr_com_03_queue_bindings_match_event_contracts`, which compares the bindings with the event schemas from
  3.7. (Refs: NFR-COM-02, NFR-COM-03, TD-013)
- [x] 7.2 Add RabbitMQ integration tests `test_nfr_com_02_trip_scheduled_routed_to_ticketing_only`,
  `test_nfr_com_02_trip_cancelled_routed_to_both_consumers`,
  `test_nfr_com_02_disruption_routed_to_notification_only`,
  `test_nfr_com_02_event_waits_in_queue_while_consumer_down` and
  `test_nfr_com_02_catch_all_binding_removed_and_redeclare_idempotent`; verify they pass against the real broker.
  (Refs: NFR-COM-02, NFR-COM-03, TD-013)

## 8. Token configuration

- [x] 8.1 Pass `JWT_PRIVATE_KEY` to core only and `JWT_PUBLIC_KEY` to ticketing and notification in
  `docker-compose.yml`, add placeholders to `.env.example`, and add a `make dev-keys` target that writes a local
  RS256 key pair into the git-ignored `.env`; verify with `test_nfr_arc_04_jwt_keys_come_from_configuration`
  (parses `docker-compose.yml` and `.env.example`) and by running `make dev-keys`. (Refs: NFR-ARC-04, NFR-SEC-01,
  TD-011)

## 9. Integration check and review

- [x] 9.1 From empty volumes, run `make validate`, `make test-integration`, `openspec validate
  add-core-schema-and-contracts --strict` and `make compose-up`; verify that every migrate service exits with code 0
  and that the health and version probes of all backends succeed. (Refs: NFR-DEP-08, NFR-ARC-04, NFR-COM-03)
- [x] 9.2 Write `review.md` in the change folder and give each claim a PASS or DEFERRED verdict, with a reason and
  follow-up when deferred; record NFR-SEC-01 as partly delivered (token contract and declared unauthorized
  responses), with enforcement deferred to FEAT-CORE-02. (Refs: NFR-ARC-04, NFR-COM-03, NFR-DEP-08, NFR-SEC-01)

## Workflow follow-up

- Set ADR-003 and ADR-004 to `Status: Accepted` only after the ticketing and notification owners approve in PR
  review.
- Confirm the retention defaults of TD-016 and the planning assumptions at the top of this file in review.
- Reword the contract-test acceptance criterion of issue #48 to "validate the contract documents".
- Open the team issue for notification channels and passenger contact data.
- Archive as the last commit of the implementation PR, after a human asks for it.
