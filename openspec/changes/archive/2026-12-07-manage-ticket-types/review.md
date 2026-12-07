# Issue 34 verification

## Scope and implementation

FR-TKT-01 and FR-TKT-02 cover staff management and public catalogue reads. FR-TKT-09 preserves issued terms. Staff authentication uses the Core RS256 profile (NFR-SEC-01). Creation requests persist the original result under a staff-scoped key (NFR-COM-06).

After PR review, CatalogueService controls the transaction and decides whether to replay a request, append a revision or update availability. The repository executes SQL on that transaction's connection. Unit tests isolate the service decisions, and PostgreSQL tests exercise the real locks, constraints and rollback.

## Verification after the service refactor

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Catalogue service rules, API, real HTTP, upgrade, failure recovery and concurrent writes on PostgreSQL 16 | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_catalogue.py` | 0 | PASS, 28 tests |
| Python quality checks | `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra` | 0 | PASS |
| OpenSpec artifacts | `openspec validate --all --strict` | 0 | PASS, 6 items |
| Compose configuration | `docker compose --env-file .env.example config -q` | 0 | PASS |
| Web owner review requested for POST idempotency and coordinated v1 input changes | GitHub reviewer request on [PR #85](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/85) | — | PASS |
| Web owner sign-off on the v1 contract | [RodrigoRLuis's review](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/85#issuecomment-7490429242) | — | PASS for the POST idempotency key and the numeric and text input limits. The reviewer will assess the archive commit for formal PR approval. |

## CI and earlier evidence

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| CI for the pre-refactor commit 39eb58a | [CI/CD Pipeline run 60](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47860904812) | 0 | PASS for backend, frontend, OpenSpec and container build/development deployment. Production deployment was skipped. |
| CI for the reviewed service refactor f5edd67 | [CI/CD Pipeline run 61](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47863032567) | 0 | PASS for backend, frontend, OpenSpec and container build/development deployment. |

Review follow-ups cover [shared authentication and startup validation](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/88), [database latency and configuration](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/89) and [staff lookup of inactive types](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/90).

The author selected the issue, requested a review after an interruption and approved the corrections. Codex implemented tests for legacy rows, SQL timeouts, exact decimal input and NUL text. Earlier local executions had intermittent Windows backfill timeouts and database disconnects. The green CI run above supersedes the pre-refactor local evidence. PR feedback then prompted the service split, two isolated service tests and this evidence update. The PR checks track CI for each subsequent commit.
