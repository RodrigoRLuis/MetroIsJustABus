# Design

## Context

See `proposal.md` for motivation and `specs/ticketing/spec.md` for acceptance behaviour. Inspection found:

| Evidence | Current state and consequence |
|---|---|
| `ticketing/app.py`, `core/app.py` | Flask factories install runtime endpoints only; neither implements JWT verification or ticket/account handlers. |
| `ticketing/requirements.txt` | Pinned Flask 3.1.0, psycopg 3.2.3, pytest and Ruff; no JWT or OpenAPI validation library. Reuse the existing runtime/database stack. |
| `ticketing/migrations/001_foundation.sql` | Only `processed_events` and `trip_read_model`; no ticket types, issued tickets or migration ledger. |
| `shared/platform_common/db.py`, `runtime.py` | Environment database configuration and transaction helper; JSON errors, correlation IDs, health/version and logging can be reused. The generic retry helper sleeps; do not use it for service unit tests or blindly replay transactions. |
| `contracts/openapi/ticketing-v1.yaml` | Only `/health` and `/version`; no resource schema, errors or security scheme. |
| `tests/test_contracts.py`, `ticketing/tests/test_ticketing_health.py` | Event-document and health checks only; no HTTP conformance or real-database ticketing coverage. |
| `docker-compose.yml`, README, archived foundation `review.md` | PostgreSQL 17 with owned persistent volume; migration execution and live persistence tests were explicitly deferred. Ticketing startup currently waits for Core even though catalogue requests need no Core data. |
| `.github/workflows/ci-cd.yml` | Default pytest job installs Core requirements, and the container job checks health/version only. New service-local test dependencies and live suites need explicit execution; shared CI/CD edits are excluded. |
| Existing main specs and ADR-001/002 | Owned databases, allowed communication, additive contracts, retry safety and existing delivery rules constrain this addition. No conflicting ticketing capability exists. |

The GitHub connector returned 404 for parent #24 and an access-related 422 for issue search. Use the user-provided title and parent association; do not invent a sub-issue number or additional issue requirements.

## Goals / Non-Goals

**Goals:** Keep business rules independently testable, serialize concurrent maintenance safely, preserve terms that a future issued ticket can reference, and make fresh/upgrade database setup reproducible.

**Non-Goals:** See proposal scope exclusions. In particular, do not add a ticket table solely to demonstrate FR-TKT-09, compute activation/expiry, interpret free-text conditions during validation, add remote token introspection, or broaden this into a platform-wide migration framework.

## Decisions

### TD-001: Ticketing-local layers and dependencies

Refs: FR-TKT-01, FR-TKT-02, NFR-ARC-04, NFR-TST-01.

Use `ticketing/handlers/ticket_types.py` for HTTP/auth/structural validation and error mapping, `services/ticket_types.py` for domain orchestration, `domain/ticket_types.py` for immutable value objects and domain errors, and `repositories/ticket_types.py` for parameterized SQL and transaction boundaries. Register a blueprint in `ticketing/app.py`; inject repository, clock and verified principal adapter through the factory. Service code imports neither Flask nor psycopg. The repository exposes atomic creation/replacement operations rather than leaking connections to handlers.

Reuse `DatabaseConfig`, `transaction` and `error_response` without moving domain models into `shared/`. Add package initializers as needed; preserve current health/version responses. Map known uniqueness/check/stale-version/database failures to domain errors, rather than treating all SQL errors as name conflicts.

Rejected: SQL in handlers (untestable business rules), shared cross-service models/databases (ownership violation), ORM/new database (unnecessary for three small tables).

### TD-002: Explicit, bounded catalogue terms

Refs: FR-TKT-01, FR-TKT-02, NFR-SEC-08, NFR-DAT-03.

Proposed review assumptions are public consultation and fixed elapsed validity; the user was asked about both during planning and no answer had arrived when drafting. These are proposed choices, not facts inferred from an existing implementation. A change of choice requires updating the delta, contract plan and corresponding tests before implementation.

The definition contains exactly `name`, `price: {amount, currency}`, `validity_duration_seconds`, `conditions_of_use`, `permitted_journeys`, `is_active`. All are required for POST and replacement PUT. Trim outer whitespace on name/conditions before validating; use 1..120 and 1..4000 characters. Amount is integer cents, 0..2147483647; currency is exactly `[A-Z]{3}` (a currency label, no conversion or claim of full ISO currency validation). Duration and journeys are positive 32-bit integers; reject booleans and floats as integers. An explicit boolean controls availability, with no scheduled publication or sale window. Terms are plain text, never evaluated markup or executable expressions.

Names are unique across active/inactive current types using trimmed names with ASCII A-Z folded to a-z. No accent folding or locale-dependent equivalence is promised. Do not make historical names unique. Deactivation retains the identity and its current name reservation; renaming releases the preceding name for another current type.

Validity is an elapsed duration, unaffected by Lisbon daylight-saving changes, local midnight or service-day times after 24:00. Store metadata in TIMESTAMPTZ and emit UTC ISO 8601; inject time for tests. Activation at purchase versus first validation remains a dependency of the future acquisition design, with no activation field or expiry calculation introduced here.

Rejected: floating point money (rounding), calendar periods/effective-dated sales (ambiguous expiry rules and unnecessary scheduling), free-form JSON conditions as an executable rule language (validation scope expansion), hard deletion (history risk), unlimited journeys represented by null/zero (not requested).

### TD-003: Immutable revisions and atomic current selection

Refs: FR-TKT-01, FR-TKT-09, NFR-DAT-01, NFR-REL-04.

Ticketing owns the following additions in `002_ticket_types.sql`:

| Table | Data and constraints | Lifecycle |
|---|---|---|
| `ticket_types` | Random UUID `id`, `current_version`, current `name` and generated normalized-name key, UTC `created_at`/`updated_at`. Unique normalized-name constraint; positive version. | Created once, current name/version updated atomically; never hard deleted in this change. |
| `ticket_type_revisions` | Random UUID `id`, `ticket_type_id` FK, integer `version`, complete definition including name and active flag, UTC `created_at`; unique `(ticket_type_id, version)`, unique `(ticket_type_id, id)`, domain CHECKs and NOT NULL constraints. | Append-only, retained indefinitely for historical/future issued-term references; no automatic purge. |
| `ticket_type_creation_requests` | Unique `(principal_scope, idempotency_key)`, normalized request fingerprint, original 201 response/Location, type/revision references and UTC creation time. | Retain alongside the type so original successful creation can be replayed after restarts/updates. Store only the agreed stable principal scope, not raw JWTs, contact information or credentials; do not log it. |

The current definition is resolved by joining `ticket_types.id/current_version` to the revision's `(ticket_type_id, version)`. Use a deferred composite FK for the current selection so identity and first revision can commit together. Current-name duplication exists only to enforce uniqueness across current types; the repository updates it with current_version inside the same transaction. Check the invariant with integration tests. Index the current join and list ordering; use database constraints for all uniqueness and numeric bounds.

A replacement submits `expected_version`; repository compares/locks the identity and appends a revision and advances selection in one transaction. A stale expected version is 409, including a repeated PUT; clients re-read before another edit. If values are unchanged with a matching version, still append a revision for a simple deterministic rule. PostgreSQL transaction rollback removes failed intermediate revisions. Disallow UPDATE/DELETE on revisions using a database trigger; application APIs expose no historical edit/delete. This is integrity enforcement, not a full staff audit/history feature.

Future issuance must reference an immutable revision, ideally with a composite FK binding type and revision plus any ticket-owned calculated values. Never resolve issued terms using current_version. Tests here use a pinned revision reference in the test harness and verify all original values after editing/deactivation/restart. Actual issued-ticket immutability acceptance remains for the future acquisition change; do not mark full FR-TKT-09 delivered until that exists.

Rejected: overwrite-in-place (breaks issued terms), only a ticket snapshot without retained catalogue revisions (no issuance exists to own that snapshot), effective dating (adds scheduling), global serial execution (unnecessary contention).

### TD-004: Contract-first REST surface and error semantics

Refs: FR-TKT-01, FR-TKT-02, NFR-COM-03, NFR-SEC-08, NFR-OBS-03.

Extend `contracts/openapi/ticketing-v1.yaml` before endpoint code; keep OpenAPI 3.0.3 and existing foundation paths. Specify closed input objects, examples, UUID/date-time formats, integer bounds, mutation headers, security, all statuses and correlated error responses. Do not introduce OpenAPI 3.1-only constructs. Define HTTP bearer/JWT security on every admin operation and explicitly empty security on public GETs; JWT profile details stay blocked on TD-005.

| Method/path | Request | Success |
|---|---|---|
| GET `/api/v1/ticket-types` | `limit` 1..100 default 20; `offset` >=0 default 0 | 200 paged active current definitions |
| GET `/api/v1/ticket-types/{ticket_type_id}` | UUID | 200 active current definition; absent/inactive 404 |
| GET `/api/v1/admin/ticket-types` | Same pagination, optional boolean `is_active`, omitted means all | 200 paged current definitions including inactive |
| GET `/api/v1/admin/ticket-types/{ticket_type_id}` | UUID | 200 current definition including inactive |
| POST `/api/v1/admin/ticket-types` | Complete definition; required `Idempotency-Key` 1..128 printable ASCII non-whitespace characters | 201 definition and Location pointing to admin detail |
| PUT `/api/v1/admin/ticket-types/{ticket_type_id}` | Complete definition plus positive integer `expected_version` | 200 replacement definition |

Responses expose `id`, `revision_id`, `version`, definition fields, `created_at` (identity creation) and `updated_at` (current revision creation). Lists are `{items, limit, offset, total}`, ordered by identity creation time then UUID; count and rows use one consistent read snapshot. Pagination is per request, not a stable multi-request snapshot while staff edit. Unknown query fields, including public `is_active`, are invalid. Do not add DELETE/PATCH or public historical-revision endpoints.

| Status | Code | Meaning |
|---|---|---|
| 400 | `INVALID_REQUEST` | JSON/content type/schema/UUID/query/header errors; reject oversized bodies at a bounded 64 KiB limit using this envelope. |
| 401 | `AUTHENTICATION_REQUIRED` | Missing/invalid/unverifiable admin token; include Bearer challenge. |
| 403 | `STAFF_ROLE_REQUIRED` | Verified principal lacks staff role. |
| 404 | `TICKET_TYPE_NOT_FOUND` | Unknown UUID, or inactive type on public detail. |
| 409 | `TICKET_TYPE_NAME_CONFLICT` | Current normalized name reserved by another type. |
| 409 | `TICKET_TYPE_VERSION_CONFLICT` | Stale expected version. |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | Scoped creation key used for different normalized input. |
| 422 | `INVALID_TICKET_TYPE` | Well-typed but invalid domain terms. |
| 503 | `TICKETING_DATABASE_UNAVAILABLE` | Connection, statement/lock deadline or transient database failure. |

All errors use `{error: {code, message, correlation_id}}` and `X-Correlation-Id`; log sanitized codes with correlation, never SQL parameters/tokens. Auth runs before parsing admin payloads or accessing persistence. Expected-version failure is not an automatic retry instruction. Keep unexpected programming errors distinguishable from dependency failure.

Rejected: unversioned or passenger-accessible mutation paths (project conventions), ambiguous PATCH merge rules (full replacement is small), 200 error payloads or raw database exceptions (poor client contracts).

### TD-005: Core-owned JWT agreement is an implementation dependency

Refs: FR-ACC-02, FR-ACC-04, NFR-SEC-01, NFR-ARC-04.

Only JWT and role values `passenger`/`staff`, verified by each backend, are settled. Before implementing auth or adding configuration, obtain the Core Backend owner's agreement on:

- allowed signing algorithm(s), issuer and Ticketing audience;
- key format, trusted key provisioning, key IDs, rotation and deployment synchronization;
- subject identity and role claim location/type, including missing/unknown role handling;
- required claims, expiration/not-before/issued-at checks, allowed clock skew, token lifetime and revocation expectations;
- actual environment variable names and test token/key fixture strategy.

Record the agreed cross-component profile in a project ADR using the next available number, with owner review. Select and pin a verification library supporting that profile at that time; do not implement a JWT parser. No concrete JWT env names, secrets, algorithm, issuer, audience or permissive defaults are invented in this proposal. Inject the verified principal into handlers; unit fakes are confined to tests and never a production bypass. Missing required verification configuration fails startup.

Runtime verification must use deployment-provisioned trusted material. Do not fetch JWKS, introspect tokens, or call Core's accounts APIs: those would create a forbidden non-backfill path. If the Core owner requires runtime remote key fetching/revocation, stop and seek a separately approved architecture ADR rather than silently extending this change.

Rejected: trusting a role header or decoding without verification (authorization bypass), shared placeholder signing secret (invented security policy), runtime Core lookup (forbidden path). The unresolved profile is an explicit prerequisite requested by the user, not a deferrable open question or authority to guess settings.

### TD-006: Local transactions, bounded dependencies and safe replay

Refs: FR-TKT-01, FR-TKT-02, NFR-COM-05, NFR-COM-06, NFR-ARC-04.

Creation stores the key scope, fingerprint and original result in the same transaction as identity/revision. Reserve the scoped key before inserting the identity, with precomputed result IDs/timestamps and deferred references, so a duplicate request cannot incorrectly hit name uniqueness before discovering its existing result. A unique database constraint serializes same-scope/key attempts. After a concurrent conflict, read the committed request record in a fresh transaction: equal normalized payload replays the original response; unequal input is 409. Failed transactions reserve no successful key; retries after lost commit acknowledgements inspect that key before attempting any new create. Always authorize before replay. Different staff have separate key scopes; name uniqueness remains global. Keep response metadata from the first result even if later edits change current terms; use the current request's correlation header.

| Interaction | Mechanism, contract and reason | Timeout, retries and failure | Consistency/duplicate handling |
|---|---|---|---|
| Web -> Ticketing catalogue/admin | Synchronous REST, `contracts/openapi/ticketing-v1.yaml`: reader/staff needs immediate result (architecture rationale NFR-COM-04). | Consultation convention: caller 200 ms per attempt, one retry after 50 ms, 450 ms worst case; admin callers use a bounded 2 s request deadline. On timeout reconcile rather than assume success. No new web code in this change. | GET safely repeatable; POST retries must preserve key/payload; PUT not automatically retried and stale expected_version conflicts. No cross-component transaction. |
| Ticketing -> owned PostgreSQL | psycopg/SQL in repository; internal persistence, no service contract or foreign database. | Proposed service-local connection/statement deadlines 1 s each, lock deadline 500 ms, no automatic transaction retries. Map transient failure/deadline to 503. Production tuning is documented and must not be mistaken for a measured 500 ms performance claim. | Single transaction per mutation, current-version predicate/row lock, database uniqueness and durable creation records. |
| Core -> Ticketing auth agreement | Design/deployment coordination only, no runtime request/event. | No network timeout/retry applies; unresolved agreement blocks auth implementation. Trusted material must be provisioned before start. | Ticketing verifies locally; key rotation coordinated through the agreed deployment profile. |

No events are produced: Core remains the sole event producer, and no requirement here asks notification of ticket type edits. Therefore no outbox, saga or multi-service consistency mechanism is added. Existing backfill and event consumer paths are unchanged. A stopped supporting service cannot affect catalogue requests once Ticketing is running; removing existing Compose startup dependencies is outside this feature.

Rejected: blind retries of ambiguous writes (duplicates/lost updates), broker publication (forbidden producer and no consumer need), synchronous Core dependency (catalogue has all data locally).

### TD-007: Service-local versioned migration and recovery

Refs: NFR-DEP-08, NFR-DAT-01, NFR-REL-04.

Add `ticketing/migrate.py` using psycopg and the existing SQL migration directory. Create a service-local `schema_migrations` ledger with filename/version, checksum and UTC applied time. Hold a PostgreSQL advisory lock while applying missing files in order; each file and ledger entry commit together, and applied checksum drift fails startup. The existing `001_foundation.sql` is safe to run once through this runner against existing foundation tables because it already uses `IF NOT EXISTS`; do not alter its contents. `002_ticket_types.sql` adds catalogue tables, checks, indexes and immutable-revision enforcement only. Ledger records remain for the lifetime of the database.

Run migrations before serving via ticketing's container startup command, without modifying the shared pipeline or other service migrations. Test both empty and foundation-populated databases. Schema changes are additive and older images ignore the new tables; rollback keeps them. A failure rolls back the current file, exits nonzero and prevents HTTP serving until a successful rerun. Do not reset shared volumes to fix an upgrade.

Rejected: migrations only in PostgreSQL first-volume initialization (misses upgrades), editing 001 (breaks released history), new migration framework across all backends (unnecessary scope).

### TD-008: Independent verification at four levels

Refs: FR-TKT-01, FR-TKT-02, FR-TKT-09, FR-ACC-02, FR-ACC-04, NFR-TST-01, NFR-TST-02, NFR-TST-03, NFR-TST-04, NFR-TST-06, NFR-TST-07, NFR-TST-09, NFR-MNT-01.

Use `ticketing/tests/unit/` with fake repositories, deterministic clocks and parameterized invalid inputs; auth tests use owner-agreed signed fixtures and injected time. Use `ticketing/tests/integration/` against a real PostgreSQL 17 container for SQL constraints, separate-connection concurrency, rollback, migration drift and restart durability. Use `ticketing/tests/contract/` to validate OpenAPI and actual Flask responses for each operation/security/error example; deliberate incompatible response/input fixtures prove checks can detect drift. Pin OpenAPI test dependencies in a ticketing-local test manifest, compatible with the shared pipeline's Python 3.11 as well as the image's 3.12.

Use `ticketing/tests/acceptance/` over real HTTP against a deployed Ticketing container and PostgreSQL, independent of Flask's in-process client. Test staff creation/update/deactivation, public terms, negative authorization and pinned revision preservation. This is an API acceptance/system slice, not a browser flow; frontend screens are excluded. Provide a test-only Compose file at `ticketing/tests/docker-compose.yml`, isolated project/volumes, and an explicit runner that builds the image, runs all four levels and returns nonzero when a required dependency is absent. Default host pytest can exclude external suites through an explicit option/marker with visible skips; the documented full command must never silently skip them. Synchronize concurrency with barriers and readiness with bounded probes; inject elapsed time rather than test sleeps.

Tasks name each failure test and map every delta scenario to verification. Run baseline health/messaging tests unchanged. Record fresh commands, exit codes and limitations in the eventual `review.md`; no application test result is claimed by this planning session. Shared CI integration/dependency installation is an owner coordination item; attaching fresh local/container evidence is required until that independent pipeline work exists.

Rejected: SQLite/mock-only repository checks (miss PostgreSQL constraints/locks), schema-file presence checks as API contract tests (no behavioural verification), fabricated issued-ticket E2E tests (issuance excluded), pipeline rewrite (explicitly excluded).

## Risks / Trade-offs

- [JWT profile absent] -> block auth/configuration work at task 1.1, obtain Core owner agreement and record an ADR; never substitute fake production trust settings.
- [Public catalogue/elapsed validity assumptions differ from product intent] -> review TD-002 before contract work; revise specs and tests together if the user changes the choice.
- [Immutable revision guarantee stops before issuance] -> verify pinned revision preservation now; future acquisition must carry FR-TKT-09 through its own actual issued-ticket tests.
- [Retained revisions and creation keys grow] -> use bounded payloads/indexes; retain minimal data indefinitely in this feature. Any purge/retention redesign must preserve issued references and replay semantics and receive a separate reviewed change.
- [Migration trigger blocks administrative corrections] -> corrections append a new revision; disaster recovery restores a backup rather than rewriting history.
- [Pipeline lacks feature dependencies/live suites] -> service-local full-test runner and fresh evidence; request pipeline-owner follow-up without changing the shared workflow or claiming CI coverage that does not exist.
- [Current Compose waits for Core] -> catalogue failure-isolation tests stop Core after startup; standalone test topology proves the request path has no Core dependency. Broader startup decoupling is separate work.

## Migration Plan

1. Resolve task 1.1 JWT agreement and confirm product assumptions; review contracts with Ticketing/Web owners before endpoint work.
2. Add and validate the OpenAPI contract/test fixtures first, then implement layers/migrations/auth. Leave all released migrations and shared workflows untouched.
3. On a test copy, run `python -m ticketing.migrate`, verify both foundation rows and new constraints, rerun safely, then test a failed migration and checksum drift. Take an environment-appropriate backup before production data changes; this feature does not introduce a backup platform.
4. Deploy the Ticketing image with owner-agreed trust material and existing `TICKETING_DATABASE_URL`; migration completes before serving. Record the migration version, image SHA and `/version`; probe health/version and the public catalogue, then perform authorized acceptance tests with isolated fixtures.
5. On failure stop promotion; roll back the application image, retain additive tables and ledger, verify old health/version and foundation rows. Never down-migrate by deleting revisions. Correct a released migration with a subsequent numbered migration; rehearse this with a disposable database.

## Dependencies and Decisions Required Before Implementation

| Item | Owner and gate | Current status |
|---|---|---|
| JWT verification profile, actual config, library/fixtures and ADR | Core Backend owner with Ticketing; before auth/config work and acceptance token generation | Unresolved; no security settings assumed. |
| Public catalogue, elapsed duration, manual availability, no hard delete | Product/Ticketing reviewer; before freezing contract | Proposed choices; asked during planning. |
| Sub-issue number/body and linkage to parent #24 | Repository access/issue owner; before final implementation PR linkage | User-provided title/parent retained; connector could not verify. |
| Contract review | Ticketing/Web owners, Core for JWT semantics | Required for the implemented interface. |
| Full-test execution and shared CI dependency gap | Ticketing test owner; shared pipeline owner separately | Service-local runner planned; pipeline edits excluded. |

No applicable decision about payment, notification contact propagation, production observability or production infrastructure is needed for this catalogue-only change. Those project-wide topics remain outside its scope.
