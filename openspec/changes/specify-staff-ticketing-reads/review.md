# Staff Ticketing contract verification

Codex drafted the Ticketing v1 interface and its OpenSpec artifacts for #125 and #90. Simão relayed the request to publish the contracts before runtime work so the Web owner could start #61.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Ticket lookup, pagination, status and period filters, staff-only authentication declarations, errors and inactive catalogue examples validate against OpenAPI. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` | 0 | PASS, 234 tests |
| Contract tests pass Ticketing lint. | `python -m ruff check ticketing/tests/test_ticketing_contract.py` | 0 | PASS |
| Runtime staff checks, pagination and public catalogue regression on the deployed service. | All three new operations are marked `x-implemented: false`. | — | DEFERRED to #125 and #90. Add HTTP and PostgreSQL tests when the handlers are implemented. |
| Feedback from Web on request parameters, types and empty states. | Contract ready for review in #61. | — | DEFERRED. Ask the Web owner to review the contract when published. |
