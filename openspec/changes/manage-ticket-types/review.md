# Issue 34 verification

## Scope and decisions

FR-TKT-01 and FR-TKT-02 are implemented by the four Ticketing v1 catalogue endpoints. FR-TKT-09 is verified with an issued ticket linked to a purchase of revision 1. NFR-SEC-01 uses local RS256 verification. NFR-COM-06 uses one PostgreSQL transaction and a unique request record per staff account and creation key. Migration 004 stores a digest of the key to bound the index entry size. Creation response snapshots remain stable after later price or availability changes.

## Execution evidence

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Python quality checks cover the new and existing components | `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra --no-cache` | 0 | PASS |
| Versioned contract, implementation plan and local Compose configuration validate | `openspec validate manage-ticket-types --strict` and `docker compose --env-file .env.example config -q` | 0 each | PASS |
| Container build and deployment | Docker Desktop engine unavailable locally | — | DEFERRED to PR CI. The HTTP acceptance test runs the real Flask service with a disposable PostgreSQL database. |
| Web owner review of stricter write inputs and the POST header | Check the eventual implementation PR for a review request | — | DEFERRED until publication. Request RodrigoRLuis as the Web owner. |

## AI-assisted work and rework

Codex implemented the plan and the regression cases. Human input selected the issue, reviewed the plan and requested implementation. Ruff found a long line in the migration inventory, corrected before final validation. An early combined Ticketing, contract and migration run passed 201 tests. During overlapping reruns, two existing Core backfill tests failed and three existing schema tests reported local connection failures. The final isolated runs below retain the original assertions.

## Final isolated runs

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Catalogue HTTP behaviour, access control, input bounds, concurrent create/update, replay after app reinitialization, historical terms, interrupted-write rollback, upgrade and rollback with PostgreSQL 16 | python -m pytest -p no:cacheprovider -q --tb=short ticketing/tests tests/test_contracts.py tests/integration/test_migrations.py | 0 | PASS, 202 passed in 57.22 s. Includes the running Flask HTTP acceptance test and existing backfill tests. |
| Repository-wide non-integration regression suite | python -m pytest -p no:cacheprovider -q -m "not integration" | 1 | DEFERRED for CI confirmation. One earlier run passed 202; repeated runs had two to four failures in the existing backfill HTTP tests on Windows loopback. A standalone rerun of test_backfill.py reproduced four failures. Neither that test file nor backfill.py differs from origin/main. |

## Pre-publication review

The author requested an interrupted-work review and accepted four corrections. PUT now initializes a legacy parent under its row lock. PostgreSQL enforces a 200 ms statement timeout, including lock waits. HTTP JSON numbers retain decimal precision through integer validation. TypeInput excludes NUL in both text fields.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Catalogue regression cases, existing Ticketing and contract tests, and Ticketing migrations | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests tests/test_contracts.py tests/integration/test_migrations.py` | 1 | Catalogue and Ticketing checks PASS. Combined run had 202 passes and two connection failures in existing Core and Notification migration tests. |
| All three migration reapplication cases on a fresh PostgreSQL 16 instance | `python -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_migrations.py::test_nfr_dep_08_applied_migrations_are_not_reapplied` | 0 | PASS, 3 passed. |
| Repository-wide non-integration regression suite | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration"` | 1, then 0 | PASS on rerun outside the sandbox, 202 passed. First run had three existing Windows loopback backfill failures. |
| Lint, spec and Compose | `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra --no-cache`, `openspec validate manage-ticket-types --strict`, `docker compose --env-file .env.example config -q` | 0 each | PASS |
Web coordination (task 1.1): PASS. GitHub request_pull_request_reviewers on PR #85 returned RodrigoRLuis as a requested reviewer. Human review is pending.
