# Verification

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| The available staff catalogue still conforms to the agreed Ticketing v1 contract. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to `origin/main`'s SHA. | 0 | PASS, 291 tests |
| Staff can read active, inactive and unpublished types with the agreed filter and ordering. The public catalogue excludes unavailable types. Unauthorized, invalid and unavailable requests return the agreed errors. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_catalogue.py` with isolated PostgreSQL 17. | 0 | PASS, 34 tests |
| Ticketing unit and contract regressions. | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to `origin/main`'s SHA. | 0 | PASS, 364 tests |
| Ticketing lint and strict OpenSpec validation. | `python -m ruff check ticketing` and `openspec validate --all --strict`. | 0, 0 | PASS |
| The deployed staff screen reads inactive types from the real endpoint. | Verify the staff catalogue in the development deployment. | — | DEFERRED until deployment, covered by the deployed Web end-to-end verification in #62. |

Codex implemented #90 using the contract approved in #126. Simão selected #90 as the first implementation. No contract shape changes were needed.
