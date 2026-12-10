# Issue 35 verification

> Follow-up #94 (2026-12-10, FR-TKT-05, TD-002). The raw-key fallback and its test case were removed. `test_fr_tkt_05_purchase_replay` still covers same-account replay and account isolation. `test_fr_tkt_05_stored_key_format` pins the exact format used by existing rows. `python -m pytest -x -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py` ran with PostgreSQL 17 and returned exit code 0 (PASS, 12 tests).

The Ticketing owner confirmed simulated payment and requested a local review before publication. Codex prepared ADR-009, implemented the purchase service, HTTP handler and repository, and added contract, service and PostgreSQL tests. The change reuses the tables from migration 003. A transaction-scoped lock serializes each passenger's purchase intent. Tests cover legacy raw keys and new digest-backed keys, replay after restart and catalogue changes, and rollback between the purchase and ticket writes.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Purchase approval and decline over live HTTP, authentication and authorization, historical terms, ticket issuance, concurrent retries, rollback, catalogue regressions and API contracts | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py ticketing/tests/test_catalogue.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 183 tests on a disposable PostgreSQL 16 instance |
| Repository-wide non-integration regression tests | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration"` | 0 | PASS, 208 passed and 80 integration tests deselected |
| Python quality checks | `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra --no-cache` | 0 | PASS |
| OpenSpec planning artifacts and current specifications | `openspec validate --all --strict` | 0 | PASS, six items |
| Compose configuration including the payment simulator default | `docker compose --env-file .env.example config -q` | 0 | PASS |
| Web owner review of the purchase contract for #59 | [Rodrigo’s review](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/91#issuecomment-7498428541) confirms the 422 outcomes, manual retries with the same key and new keys for deliberate purchases. TD-003 and the published contract specify a 4 s timeout per attempt. | — | PASS |

The initial combined test run returned exit 1 with 173 passes, six failures and three setup errors. Symptoms included PostgreSQL connection loss and HTTP 503 responses. The successful combined run used a fresh loopback cluster with SSL and GSS negotiation disabled for the disposable test connection. These settings applied only to the local test invocation. A service-level test was added between the two runs to verify that replay skips the payment decision.

## Local review before publication

The feature catalogue now links the confirmed payment decision in ADR-009. The decline integration test submits the same purchase intent from two concurrent HTTP handlers and checks that the simulator receives the catalogue price and currency exactly once. A third request after switching the simulator to approval still returns the original decline. The database contains one failed purchase and zero tickets.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Purchase, catalogue and contract regressions including concurrent decline | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_purchases.py ticketing/tests/test_catalogue.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 183 tests on PostgreSQL 16 in 31.99 s |
