# Staff Ticketing contract verification

Codex drafted the Ticketing v1 interface and its OpenSpec artifacts for #125 and #90. Simão relayed the request to publish the contracts before runtime work and authorized publication and the review corrections. Contract approval from the Web owner is pending.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Ticket lookup, the `state` filter, pagination, UTC purchase bounds across clock changes and midnight, staff-only declarations, errors and inactive catalogue examples validate against OpenAPI. | Set `EVENT_CONTRACT_BASE_REF` to `5b1cae7a14f5aa2c45a2b2874b6ac3e8c76db491`, then run `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py`. | 0 | PASS, 258 tests after updating from main |
| Contract tests pass Ticketing lint. | `python -m ruff check ticketing/tests/test_ticketing_contract.py` | 0 | PASS |
| Runtime staff checks, pagination and public catalogue regression on the deployed service. | All three new operations are marked `x-implemented: false`. | — | DEFERRED to #125 and #90. Add behavioural specs and HTTP and PostgreSQL tests when the handlers are implemented. |
| Feedback from Web on request parameters, types and empty states. | Simão selected `state` to match the response field. RodrigoRLuis is a requested reviewer on [PR #126](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126). | — | DEFERRED pending Web review and agreement on the invalid-period status. |
| Staff lookup across passenger accounts. | TD-001 records the proposed permission and the existing passenger ownership checks. | — | DEFERRED. Confirm the intended interpretation of invariant 1 with the team before runtime implementation. |

The [automated review](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126#issuecomment-7534288399) identified missing Lisbon time-boundary scenarios, unspecified cursor mismatch handling and a required environment variable omitted from the original evidence. The contract, tests and OpenSpec now cover those cases. The review run initially failed the event compatibility check without the base SHA. It passed after setting `EVENT_CONTRACT_BASE_REF`.
