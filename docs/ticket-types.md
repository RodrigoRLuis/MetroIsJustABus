# Ticket types

Implements FR-TKT-01/02; immutable revisions prepare FR-TKT-09. See the
`add-ticket-types-management` change for decisions and acceptance scenarios.

The contract is `contracts/openapi/ticketing-v1.yaml` (OpenAPI 3.0.3). Public GET
list/detail use `/api/v1/ticket-types`; staff GET list/detail, POST and PUT use
`/api/v1/admin/ticket-types`. Default pagination is limit=20/offset=0, max limit=100.
Public results include current active types only. The admin contract includes
inactive types and a staff JWT requirement. JWT integration is blocked until the
Core owner agrees its verification profile; no auth settings or signing keys are
assumed. Production management routes must not be enabled with test credentials.

Definitions contain name, integer-cent price plus three-uppercase-letter currency,
positive elapsed `validity_duration_seconds`, plain-text `conditions_of_use`,
positive `permitted_journeys` and boolean `is_active`. Duration is not a calendar
day and does not calculate activation/expiry. Local midnight, Lisbon DST and trip
service times beyond 24:00 do not change it. All metadata instants are UTC.

POST requires an `Idempotency-Key` (1..128 printable non-whitespace ASCII chars).
Matching normalized input in the same verified-principal scope returns the
original body and Location after restart or subsequent edits. Different input
returns 409 `IDEMPOTENCY_KEY_CONFLICT`. PUT replaces every field and requires
`expected_version`; even unchanged terms append a revision. A repeated/stale PUT
returns 409 `TICKET_TYPE_VERSION_CONFLICT`; re-read before another edit.

Structural/content-type/UUID/query/header failures return 400 `INVALID_REQUEST`;
well-typed invalid terms return 422 `INVALID_TICKET_TYPE`. Other codes are 401
`AUTHENTICATION_REQUIRED`, 403 `STAFF_ROLE_REQUIRED`, 404 `TICKET_TYPE_NOT_FOUND`,
409 `TICKET_TYPE_NAME_CONFLICT`, and 503 `TICKETING_DATABASE_UNAVAILABLE`. Errors
use `{error: {code, message, correlation_id}}` and `X-Correlation-Id`.

For a running development service, consultation examples are:

```text
curl -fsS "http://localhost:8001/api/v1/ticket-types?limit=20&offset=0"
curl -fsS "http://localhost:8001/api/v1/ticket-types/<id-from-list>"
```

Current names are trimmed and ASCII-case-insensitively unique even when inactive.
Historical names need not be unique. Deactivate instead of deleting. Ticketing
retains identities, immutable revisions, migration ledger and minimal creation
retry records indefinitely in this change. Never store raw JWTs in retry records
or logs. Corrections append revisions; future issuance must pin an immutable
revision or snapshot, never look up issued terms through the current selection.

## Verification and CI

Install `ticketing/tests/requirements.txt` using a current Python 3.11/3.12
patch release. Run unit/contract tests with `python -m pytest ticketing/tests/unit
ticketing/tests/contract`. Real-dependency suites use an isolated PostgreSQL 17
container, not SQLite. Test commands and evidence are recorded in the change's
`review.md`. Authentication-dependent verification remains blocked, not passed
or substituted with fake JWT verification.

The shared CI workflow installs Core, Notification and Ticketing test requirements
together, including PyYAML and the OpenAPI validators, and runs `pip check`.
The existing repository-wide coverage command retains Core and Notification
execution. Its external skips are reported with `-ra`; a subsequent isolated
Docker suite runs every implemented Ticketing test with required real dependencies
and no external skips. JUnit and container logs are uploaded even on failure.
This CI integration was explicitly authorized after the initial feature work.
The outstanding authentication agreement still limits full feature completion.

## Current integration boundary

Public list/detail handlers are registered in the normal service factory. The
management blueprint exists as an injectable adapter, tested with explicitly
test-only verified principals. **Production startup does not register management
routes** until a real Core-agreed local JWT verifier is implemented. Test adapter
coverage is not JWT verification evidence. Signed-token acceptance, missing-trust
startup behaviour and final production configuration remain incomplete.

The user approved the planned public/elapsed-duration/deactivation choices for
implementation. Interface-owner review of the concrete OpenAPI document remains
an external review item; no agent approves it on behalf of Web or Core.

## Reproducible tests

```text
python -m pip install -r ticketing/tests/requirements.txt
python -m ticketing.tests.run --independent
python -m ticketing.tests.run --all
```

The independent command builds Ticketing, starts an isolated PostgreSQL 17/API
Compose project, runs unit, contract, integration and public HTTP acceptance
checks, including restart/outage recovery, and removes only its own containers
and volumes. JUnit and container logs remain in `reports/ticketing/<project>/`.
The full command runs available checks but **returns exit 2 while the JWT blocker
remains**. This is intentional incomplete-status reporting, not a green full
suite. Neither command silently substitutes mocks for real dependencies.
Ordinary host pytest explicitly reports external tests as skipped without test
URLs; `--ticketing-external` makes missing dependencies fail instead.
The runner also builds the previous image from `shared/` and `ticketing/` at
`--previous-ref` (default `HEAD^`). CI fetches repository history and passes the
PR base commit SHA explicitly, so the baseline is the release before the change.
For multi-commit branches, pass the intended base commit explicitly when running
locally; the selected Git object must be available in the checkout. The suite
swaps to that image with the upgraded schema retained, probes
health/version and foundation/catalogue data, then restores the new image. Source
archive, image identifiers and the previous source commit remain in the same
reports directory. The current image represents an uncommitted worktree, not a
new source commit. The rollback Compose override is test-only and isolated.

## Migrations and recovery

Set the existing `TICKETING_DATABASE_URL` and run `python -m ticketing.migrate`,
or use the README's service-container command. `schema_migrations` records applied
filenames/checksums/timestamps. An advisory lock serializes migration processes;
each SQL file and its ledger record commit atomically. A second run is a no-op.
`001_foundation.sql` is unchanged and safe on existing foundation tables; new
`002_ticket_types.sql` adds catalogue tables, constraints/indexes and immutable
revision enforcement. The current-name/version FK also prevents drift between
the name reservation and selected revision. Constraint violations map by exact
constraint identity; programming errors are not converted into name conflicts.

Back up environment data before rollout. Never edit an applied SQL file, remove
production volumes or rewrite historical revisions. On failure, serving does not
start; inspect the schema and ledger, restore the previous image and retain the
additive tables. Existing health/version and foundation data remain compatible.
Use a subsequent numbered migration to correct released schema. A database
connection/statement/lock failure returns a sanitized 503 without partial writes;
after an uncertain creation commit, reconcile using the original key and payload.
Repository connection/statement timeouts are bounded at 1 second, lock waits at
500 ms, with no automatic transaction retries. The complete connect attempt,
including DNS resolution, has a one-second deadline and at most four outstanding
attempts; connections completing after the deadline are closed without executing
SQL. This avoids relying solely on libpq's timeout, which does not bound DNS.
These are bounds, not measured
performance claims. Staff HTTP failures cannot be verified until auth integration.
