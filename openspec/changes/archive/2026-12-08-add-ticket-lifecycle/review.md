# Issue 36 verification

Codex implemented the ticket reads, lifecycle policy, contract update and tests. The change builds on the purchase blueprint refactor from #95 and uses the existing stored purchase revision and validity window.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| The OpenAPI contract specifies ticket states, validity bounds and the dependency error. The contract test ran before the handlers were written in the same commit. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 8 tests |
| An injected clock covers issuance, exclusive expiry, exhaustion and windows crossing local midnight and both daylight-saving transitions. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticket_lifecycle.py` | 0 | PASS, 4 tests before the review follow-up |
| PostgreSQL integration verifies account isolation, historical revisions, empty lists, read-only state evaluation and recovery after a real statement timeout. Purchase, catalogue and contract regressions also pass. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticket_lifecycle.py ticketing/tests/test_ticket_api.py ticketing/tests/test_purchases.py ticketing/tests/test_catalogue.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 206 tests on disposable PostgreSQL 16 |
| Ticketing lint and strict OpenSpec validation pass. | `python -m ruff check ticketing` and `openspec validate --all --strict` | 0, 0 | PASS |
| The initial implementation passed Linux Backend Quality & Tests. | [CI run 111 on `05e813b`](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/47993068082) | 0 | PASS on Linux. The local Windows run had 357 passes and failed the Bash deployment key-generation test. |
| Web owner review request for the GET contract used by #59. | GitHub lists RodrigoRLuis as a requested reviewer on [PR #103](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/103). | — | PASS for the request. |
| Web owner confirmation of the response shape, state values, equivalent 404s and GET retry policy. | Awaiting the Web owner's review on [PR #103](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/103). | — | DEFERRED pending Rodrigo's contract confirmation and approval on the PR before merge. |

The first PostgreSQL run exposed a test using the Core-only response helper to check the Ticketing schema, alongside intermittent local database connection errors. The test now checks the Ticketing schema URI directly, and the complete targeted suite passed against a fresh PostgreSQL cluster. The repository-wide suite initially lacked the declared Core Argon2 dependency. Installing it into the local virtual environment allowed collection and execution.

## Review follow-up

The [automated review](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/103#issuecomment-7506884344) identified the missing domain transition and service layer. The domain now calculates the next lifecycle state or rejects an invalid transition. The service evaluates effective state once per request and leaves HTTP serialization to the blueprint. Issue #37 will persist the journey update when it records a boarding validation.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Successful consumption, exhaustion, rejected transitions, unknown persisted states, one clock sample per list and unchanged HTTP behaviour. Includes purchase, catalogue and contract regressions. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticket_lifecycle.py ticketing/tests/test_ticket_api.py ticketing/tests/test_purchases.py ticketing/tests/test_catalogue.py ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 213 tests on PostgreSQL 16 |
| Ticketing lint and OpenSpec validation after the review changes. | `python -m ruff check ticketing` and `openspec validate --all --strict` | 0, 0 | PASS |
| The ticket service lists effective states, evaluates time once per list, and returns an owned ticket or a missing result. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticket_service.py ticketing/tests/test_ticket_lifecycle.py ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 21 tests |
| The review corrections passed the required CI jobs before the archive. | [CI run 123 on `0173052`](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48078155659) | 0 | PASS |
