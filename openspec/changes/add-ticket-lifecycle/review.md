# Issue 36 verification

Codex implemented the ticket reads, lifecycle policy, contract update and tests. The change builds on the purchase blueprint refactor from #95 and uses the existing stored purchase revision and validity window.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| The OpenAPI contract specifies the ticket states, validity bounds and dependency error before handler implementation. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 8 tests |
| An injected clock covers issuance, exclusive expiry, exhaustion and windows crossing local midnight and both daylight-saving transitions. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticket_lifecycle.py` | 0 | PASS, 4 tests |
| PostgreSQL integration verifies account isolation, historical revisions, empty lists, read-only state evaluation and recovery after a real statement timeout. Purchase, catalogue and contract regressions also pass. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticket_lifecycle.py ticketing/tests/test_ticket_api.py ticketing/tests/test_purchases.py ticketing/tests/test_catalogue.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 206 tests on disposable PostgreSQL 16 |
| Ticketing lint and strict OpenSpec validation pass. | `python -m ruff check ticketing` and `openspec validate --all --strict` | 0, 0 | PASS |
| Repository-wide non-integration regression suite. | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration"` | 1 | DEFERRED pending Linux CI. 357 passed and 121 were deselected. The deployment key-generation test failed when invoking Bash on the Windows host. |
| Web owner review request for the GET contract used by #59. | GitHub lists RodrigoRLuis as a requested reviewer on [PR #103](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/103). | — | PASS for the request. Web feedback and approval are pending. |

The first PostgreSQL run exposed a test using the Core-only response helper to check the Ticketing schema, alongside intermittent local database connection errors. The test now checks the Ticketing schema URI directly, and the complete targeted suite passed against a fresh PostgreSQL cluster. The repository-wide suite initially lacked the declared Core Argon2 dependency. Installing it into the local virtual environment allowed collection and execution.
