# Verification

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Both staff reads preserve the contract approved in #126. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to the SHA of `origin/main`. | 0 | PASS, 291 tests |
| Staff can consult tickets across accounts with filters and stable pages. Purchase bounds handle Lisbon clock changes and midnight. Passenger isolation and validation history still work. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticket_api.py ticketing/tests/test_validation_history.py` with isolated PostgreSQL 17. | 0 | PASS, 27 tests |
| Ticketing unit and contract regressions. | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to the SHA of `origin/main`. | 0 | PASS, 371 tests |
| Ticketing lint and strict OpenSpec validation. | `python -m ruff check ticketing` and `openspec validate --all --strict`. | 0, 0 | PASS |
| The staff Web screen reads from the deployed Ticketing service. | Verify the staff ticket screen against the development deployment. | — | DEFERRED to deployed Web verification in #62. |

Codex implemented #125 using the contract approved in #126. Simão authorised the implementation on a branch based on `main` while #90 remained under review.
