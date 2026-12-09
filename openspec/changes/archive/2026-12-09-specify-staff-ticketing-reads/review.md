# Staff Ticketing contract verification

Codex drafted the Ticketing v1 interface and its OpenSpec artifacts for #125 and #90. Simão relayed the request to publish the contracts before runtime work and authorized publication and the review corrections. Contract approval from the Web owner is pending.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Ticket lookup, the `state` filter, pagination, UTC purchase bounds across clock changes and midnight, 400 for invalid periods, staff-only declarations and inactive catalogue examples validate against OpenAPI. | Set `EVENT_CONTRACT_BASE_REF` to `5b1cae7a14f5aa2c45a2b2874b6ac3e8c76db491`, then run `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py`. | 0 | PASS, 257 tests after replacing the dedicated 422 example with the shared 400 response |
| Contract tests pass Ticketing lint. | `python -m ruff check ticketing/tests/test_ticketing_contract.py` | 0 | PASS |
| Runtime staff checks, pagination and public catalogue regression on the deployed service. | All three new operations are marked `x-implemented: false`. | — | DEFERRED to #125 and #90. Add behavioural specs and HTTP and PostgreSQL tests when the handlers are implemented. |
| Feedback from Web on request parameters, types and empty states. | Simão selected `state` to match the response field. This PR selects 400 INVALID_INPUT for invalid purchase bounds, following the existing occupancy history convention. RodrigoRLuis is a requested reviewer on [PR #126](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126). | — | DEFERRED pending Web approval. Align the acceptance criteria in #125 with the approved contract. |
| Staff lookup across passenger accounts. | Invariant 1 and TD-001 preserve the account ownership rule and limit the exception to the two read-only staff ticket routes under FR-TKT-10. ADR-010 records the decision and alternatives. | — | DEFERRED pending acceptance of ADR-010 and verification of runtime enforcement in #125. |

The [automated review](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126#issuecomment-7534288399) identified missing Lisbon time-boundary scenarios, unspecified cursor mismatch handling and a required environment variable omitted from the original evidence. The contract, tests and OpenSpec now cover those cases. The review run initially failed the event compatibility check without the base SHA. It passed after setting `EVENT_CONTRACT_BASE_REF`.

## Archive verification

The Web owner approved [PR #126](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/126), which merged the contracts. Runtime verification remains tracked in #125 and #90.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| The contracts in `main` still validate. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_ticketing_contract.py tests/test_contracts.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main`. | 0 | PASS, 291 tests |
| The synced specifications remain valid after archival. | `openspec validate --all --strict` | 0 | PASS, 13 specifications |
