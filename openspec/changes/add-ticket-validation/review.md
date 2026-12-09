# Verification

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Validation contract, examples, roles and error declarations | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 15 tests |
| Boarding policy, UTC boundaries, unit and Ticketing contract regressions | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main` | 0 | PASS, 318 tests, 49 deselected |
| Passenger HTTP authorization, idempotency, ledger and journey atomicity, final-journey races, compatible migration and boarding projection | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_validations.py ticketing/tests/test_occupancy.py ticketing/tests/test_ticketing_schema.py` against isolated PostgreSQL 16 | 0 | PASS, 26 tests |
| Ticketing lint and strict OpenSpec validation | `python -m ruff check ticketing` and `openspec validate --all --strict` | 0, 0 | PASS, including 12 OpenSpec items |
| Staff history contract and separation from the standard Ticketing app | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main` | 0 | PASS, 320 tests, 53 deselected |
| Staff history filters, selected totals, UTC boundaries, role checks and storage failure in an isolated app, plus boarding regressions | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_validation_history.py ticketing/tests/test_validations.py` against isolated PostgreSQL 16 | 0 | PASS, 15 tests |
| Staff history activation in Ticketing | The versioned operation remains marked `x-implemented: false`. The standard app does not register the staff history blueprint. | — | DEFERRED pending team acceptance of ADR-012 and Web review of the history contract, tracked in tasks 3.1 and 3.2 |

The initial test launch failed while OpenSSL generated fixture keys on Windows. Successful runs used Git for Windows' OpenSSL. The first PostgreSQL run had intermittent Windows socket disconnects, including during fixture creation and migrations. An isolated rerun used `PGSSLMODE=disable` and `PGGSSENCMODE=disable` for the temporary loopback database and passed.
