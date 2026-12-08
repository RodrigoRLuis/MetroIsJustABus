# Issue 38 verification

Codex implemented the current occupancy and staff history APIs, local snapshot lookup with Core backfill, and a Ticketing worker that projects accepted validation rows into PostgreSQL observations. The change reuses migration 003. The initial contract test ran before the API handlers were written.

| Claim | Command or evidence | Exit | Verdict |
| --- | --- | --- | --- |
| OpenAPI documents existing response shapes, history bounds and the dependency error. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_ticketing_contract.py` | 0 | PASS, 9 tests |
| The occupancy service rejects malformed Core payloads without persisting a snapshot or returning a false estimate. | `python -m pytest -q -p no:cacheprovider ticketing/tests/test_occupancy_service.py` | 0 | PASS, 3 tests |
| Public and staff reads, cache-miss backfill, newer snapshot preservation, storage failure, capacity bounds, concurrent projection, rollback, replay, and existing Ticketing and contract regressions. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_occupancy.py ticketing/tests/test_ticketing_contract.py ticketing/tests/test_backfill.py ticketing/tests/test_catalogue.py ticketing/tests/test_purchases.py ticketing/tests/test_ticket_api.py tests/test_contracts.py` | 0 | PASS, 251 tests against disposable PostgreSQL 16 |
| Ticketing lint, Compose configuration and strict OpenSpec validation. | `python -m ruff check ticketing`, `docker compose --env-file .env.example config -q`, `openspec validate --all --strict` | 0, 0, 0 | PASS |
| Web owner review request for the public read and cold-read behaviour for #59. | GitHub lists RodrigoRLuis as a requested reviewer on [PR #113](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/113). | — | PASS for the request. |
| Web confirmation of the API and timeout behaviour. | Awaiting the Web owner's response on PR #113. | — | DEFERRED. Record the outcome after review. |
| Delivery of Core trip updates to cached snapshots. | The first phase exercises local reads, persisted REST backfill and version checks. The current Ticketing consumer is not connected to the queue. | — | DEFERRED. Wire the existing trip event queue to persistent snapshot refresh before claiming live Core capacity updates. |
| Terminal alighting rule and end-to-end update from a #37 boarding. | Projection tests use committed test validations. | — | DEFERRED. Confirm the rule with the team, then exercise the complete flow with the #37 endpoint and deployment smoke tests. |

## Review follow-up

The [automated review on PR #113](https://github.com/RodrigoRLuis/MetroIsJustABus/pull/113#issuecomment-7522534395) identified failure propagation in projection and missing retention detail. The worker now isolates each validation, advances past failed work and retries it on a later pass. Invalid capacity is rejected when a trip snapshot is parsed. TD-002 records the append-only lifetime retention policy and the rollback compatibility of the existing schema.

| Claim | Command | Exit | Verdict |
| --- | --- | --- | --- |
| Invalid trip data cannot starve healthy trips, including across batch boundaries. The worker retries an unexpected scan error and a repaired trip can resume projection. The existing Ticketing and contract regressions pass. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_occupancy.py ticketing/tests/test_occupancy_service.py ticketing/tests/test_occupancy_worker.py ticketing/tests/test_ticketing_contract.py ticketing/tests/test_backfill.py ticketing/tests/test_catalogue.py ticketing/tests/test_purchases.py ticketing/tests/test_ticket_api.py tests/test_contracts.py` | 0 | PASS, 286 tests with disposable PostgreSQL 16 |
| Lint, Compose configuration and strict OpenSpec validation after the review changes. | `python -m ruff check ticketing`, `docker compose --env-file .env.example config -q`, `openspec validate --all --strict` | 0, 0, 0 | PASS |
