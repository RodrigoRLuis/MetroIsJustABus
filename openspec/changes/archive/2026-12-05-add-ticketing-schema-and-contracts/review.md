# Issue 33 verification

GitHub issue #33 was read before implementation. Its five acceptance criteria map to the following evidence. Work was based on main and the Core contracts in that branch.

| Claim | Command or inspection | Exit | Verdict |
| --- | --- | --- | --- |
| The data model, relationships, retention and Core boundary are documented | Read docs/ticketing.md alongside migration 003 and the trip producer contracts | Manual | PASS |
| Versioned REST operations and their examples validate, including auth declarations, retry semantics and backfill failure | .venv/Scripts/python -m pytest -q ticketing/tests/test_ticketing_contract.py tests/test_contracts.py | 0 | PASS, 142 tests |
| Migration 003 applies on fresh and populated installations, preserves foundation rows, survives repeat application and supports rollback and reapplication | .venv/Scripts/python -m pytest -p no:cacheprovider -q ticketing/tests tests/test_contracts.py tests/integration/test_migrations.py | 0 | PASS, 175 tests on disposable PostgreSQL 16 |
| One purchase can issue at most one ticket under concurrent transactions. Invalid revision references, duplicate boarding contributions, rejected validation contributions and deletion of validation history by the application role fail | Same 175-test run, ticketing/tests/test_ticketing_schema.py | 0 | PASS |
| Ticketing consumes a real Core trip response and producer event examples | Same 175-test run, Ticketing integration and contract suites | 0 | PASS |
| Changed Python passes project lint | .venv/Scripts/ruff check ticketing tests/integration/test_migrations.py --no-cache | 0 | PASS |
| Change matches the OpenSpec schema | openspec validate add-ticketing-schema-and-contracts --strict | 0 | PASS |

## AI-assisted work and rework

The user confirmed the GitHub scope and requested implementation. The agent drafted and tested the contracts, SQL and documentation. Initial sandboxed PostgreSQL test runs hit Windows temporary-directory permission errors (exit 1). The same tests then passed with temporary-directory access. Ruff identified a long line, corrected before the final run. Human PR review and hosted CI are release gates. Runtime domain routes belong to issues #34–#38.

## PR review follow-up, 2026-12-06

The Web owner requested a rejection reason and automated review identified overlapping 200/422 outcomes. An expired ticket now has one documented outcome, a recorded 200 rejection with TICKET_EXPIRED. A stop outside the trip returns 422 before a decision. TD-001 and the Ticketing guide record the proposed v1 retention period for team review.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Validation examples and conditional reason codes match the contract | python -m pytest -p no:cacheprovider -q ticketing/tests/test_ticketing_contract.py tests/test_contracts.py | 0 | PASS, 144 tests |
| Changed test passes lint | ruff check ticketing/tests/test_ticketing_contract.py --no-cache | 0 | PASS |
| Main specifications validate | openspec validate --all --strict | 0 | PASS, 4 specifications |

## Database rejection code follow-up

Rodrigo identified that a stored rejection could violate the OpenAPI pattern. The new PostgreSQL regression uses the application role to insert a rejected validation with a lowercase, space-separated reason, then retries with TICKET_EXPIRED.

| Command | Exit | Verdict |
| --- | --- | --- |
| python -m pytest -p no:cacheprovider -q ticketing/tests/test_ticketing_schema.py -k rejected_validation_requires_contract_reason_code | 1 before the fix, 0 after | PASS. After retrying an initial local connection error, the test reproduced the missing constraint on migration 003. With the corrected migration PostgreSQL rejected the malformed value and accepted the contract value. |
| python -m pytest -p no:cacheprovider -q ticketing/tests/test_ticketing_contract.py tests/test_contracts.py | 0 | PASS, 144 tests |
| ruff check ticketing/tests/test_ticketing_schema.py --no-cache | 0 | PASS |
| openspec validate --all --strict | 0 | PASS, 4 specifications |
