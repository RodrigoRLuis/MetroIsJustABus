# Issue 38 verification

Codex implemented the current occupancy and staff history APIs, local snapshot lookup with Core backfill, and a Ticketing worker that projects accepted validation rows into PostgreSQL observations. The change reuses migration 003. The initial contract test ran before the API handlers were written.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| OpenAPI documents existing response shapes, history bounds and the dependency error. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 9 tests |
| The occupancy service rejects malformed Core payloads without persisting a snapshot or returning a false estimate. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_occupancy_service.py` | 0 | PASS, 3 tests |
| Public and staff reads, cache-miss backfill, newer snapshot preservation, storage failure, capacity bounds, concurrent projection, rollback, replay, and existing Ticketing and contract regressions. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_occupancy.py ticketing/tests/test_ticketing_contract.py ticketing/tests/test_backfill.py ticketing/tests/test_catalogue.py ticketing/tests/test_purchases.py ticketing/tests/test_ticket_api.py tests/test_contracts.py` | 0 | PASS, 251 tests against disposable PostgreSQL 16 |
| Ticketing lint, Compose configuration and strict OpenSpec validation. | `python -m ruff check ticketing`, `docker compose --env-file .env.example config -q`, `openspec validate --all --strict` | 0, 0, 0 | PASS |
| Web owner review request for the public read and cold-read behaviour for #59. | GitHub lists RodrigoRLuis as a requested reviewer on [PR #113](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/113). | — | PASS for the request. |
| Web confirmation of the API and timeout behaviour. | Rodrigo approved [PR #113](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/113) as Web owner. He confirmed the response fields, handling for 404 and 503, and a 200 ms timeout with one retry after 50 ms, plus a manual retry for cold reads. | — | PASS |
| Delivery of Core trip updates to cached snapshots. | The first phase exercises local reads, persisted REST backfill and version checks. The Ticketing consumer is not connected to the queue. | — | DEFERRED to [#38](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/38). Verify newer Core snapshots update cached capacity while replay and older versions leave it intact. |
| Terminal alighting rule. | The team has yet to confirm an estimate. | — | DEFERRED to [#38](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/38). Confirm the terminal cutoff and verify it across midnight and daylight-saving transitions before adding it to the main spec. |
| End-to-end update from a #37 boarding. | The projector has been tested with committed test validations. The real boarding endpoint is tracked in #37. | — | DEFERRED to [#38](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/38). Verify an accepted #37 request updates occupancy once, including a replay. |

## Review follow-up

The [automated review on PR #113](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/113#issuecomment-7522534395) identified failure propagation in projection and missing retention detail. The worker now isolates each validation, advances past failed work and retries it on a later pass. Invalid capacity is rejected when a trip snapshot is parsed. TD-002 records the append-only lifetime retention policy and the rollback compatibility of the existing schema.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Invalid trip data cannot starve healthy trips, including across batch boundaries. The worker retries an unexpected scan error and a repaired trip can resume projection. The existing Ticketing and contract regressions pass. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_occupancy.py ticketing/tests/test_occupancy_service.py ticketing/tests/test_occupancy_worker.py ticketing/tests/test_ticketing_contract.py ticketing/tests/test_backfill.py ticketing/tests/test_catalogue.py ticketing/tests/test_purchases.py ticketing/tests/test_ticket_api.py tests/test_contracts.py` | 0 | PASS, 286 tests with disposable PostgreSQL 16 |
| Lint, Compose configuration and strict OpenSpec validation after the review changes. | `python -m ruff check ticketing`, `docker compose --env-file .env.example config -q`, `openspec validate --all --strict` | 0, 0, 0 | PASS |

## First-phase archive

The archive covers current occupancy, staff history and projection of committed accepted validations. The three follow-up items above remain on #38. The terminal alighting behaviour is excluded from the published specification until the team agrees and implements it.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| Unit and contract checks before archiving the approved code. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_occupancy_worker.py ticketing/tests/test_occupancy_service.py ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 17 tests |
| Linux backend, frontend, OpenSpec and development deployment smoke checks. | [CI #146, commit `7e4d077`](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48104870768) | 0 | PASS |
