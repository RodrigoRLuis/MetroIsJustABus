# Issue 170 verification

Simão confirmed the agreement with the Web owner on manual reconciliation in the simulated payment flow.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| The OpenAPI purchase contract distinguishes temporary failure, unresolved purchase and definitive cancellation (TD-002). | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 17 tests. The first run exposed an existing assertion on the replay description, which was retained in the revised wording. |
| Web preserves the exact intent after an unresolved response or dependency failure and allows a new key after cancellation (TD-002). | `npm test` in `web/`, including `test_fr_tkt_05_reconcile_purchase_and_start_a_new_intent` | 0 | PASS, 227 tests. |
| Web production build and type checks, including E2E sources. | `npm run build` and `npm run lint` in `web/` | 0 | PASS. |
| Compose resolves the existing migration service used by the operator procedure (TD-001). | `docker compose --env-file .env.example config -q` | 0 | PASS. |
| The operator can reconcile both incomplete states, duplicate attempts retain one decision, and the passenger receives only outcomes belonging to their account (TD-001, TD-002). The same tests check refusal to write from the app role, refusal without payment confirmation, existing tickets and declines, and transactional rollback on failure. | `python -m pytest -x -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py ticketing/tests/test_ticketing_schema.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` with PostgreSQL 17 and the full `EVENT_CONTRACT_BASE_REF` SHA. | 0 | PASS, 345 tests. Before the passing run, the combined suite required the full base SHA and a repeat after a transient local database connection failure. |
| The migration rollback works with an empty cancellation table and preserves committed cancellation records, including after locking the table while checking for stored outcomes. | `python -m pytest -x -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py::test_fr_tkt_05_reconcile_incomplete_purchase ticketing/tests/test_ticketing_schema.py::test_nfr_dep_08_ticketing_migration` with PostgreSQL 17. | 0 | PASS, 3 tests. |
| Python lint and OpenSpec validation. | `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra` and `openspec validate --all --strict`. | 0 | PASS, 17 OpenSpec items. |
| Recovery through a deployed environment. | [Follow-up #183](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/183) tracks the seeded test in a disposable development deployment. | — | DEFERRED. The HTTP flow and CLI were verified against local PostgreSQL, and Web feedback was verified with contract-shaped responses. A deployed recovery fixture was not exercised. |

## Review follow-up for PR #182

The operator CLI delegates to the reconciliation service. TD-002 records the status-code compatibility exception, and #183 remains open for deployed verification independently of #170.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| The reconciliation service decides eligibility before writing. Tests cover refusal, cancellation replay, inaccessible database handling, the absence of an HTTP reconciliation route, and the PostgreSQL operator and replay flow. | `python -m pytest -x -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py ticketing/tests/test_ticketing_schema.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` against PostgreSQL 17. | 1 | PASS for all 24 purchase tests. The combined run stopped on a connection failure during the following schema suite. |
| Purchase and shared contract checks, including stable HTTP outcomes. | `python -m pytest -x -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` with the full `EVENT_CONTRACT_BASE_REF` SHA. | 0 | PASS, 325 tests. |
| Ticketing migration and schema checks. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_schema.py` against an isolated PostgreSQL 17 instance after retrying the local connection. | 0 | PASS, 5 tests. |
