# Verification

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Core capacity updates reach Ticketing through the outbox and RabbitMQ. Duplicate, older and invalid deliveries do not change the estimate, and historical observations retain their capacity. | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_trip_events.py ticketing/tests/test_trip_event_worker.py ticketing/tests/test_occupancy.py ticketing/tests/test_occupancy_service.py ticketing/tests/test_occupancy_worker.py ticketing/tests/test_validations.py::test_fr_val_04_committed_boarding_projects_once` with isolated PostgreSQL 16 and RabbitMQ | 0 | PASS, 29 tests |
| Ticketing unit and contract tests, shared messaging compatibility and broker bindings. | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py tests/test_messaging.py tests/test_broker_topology.py tests/test_event_routing.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main` | 0 | PASS, 422 tests, 62 deselected |
| Compose configuration, Ticketing lint and strict OpenSpec validation. | `docker compose --env-file .env.example config -q`; `python -m ruff check ticketing`; `openspec validate --all --strict` | 0, 0, 0 | PASS, including 15 OpenSpec items |

Test environment: `TEST_POSTGRES_URL` pointed to the isolated local PostgreSQL instance and `TEST_RABBITMQ_URL` pointed to the Compose integration broker. The Windows checkout's CRLF line endings prevented the shell loader from starting, so the test broker imported the same `infra/rabbitmq/definitions.json` with `rabbitmqctl import_definitions`. The real Core-to-Ticketing test passed through those bindings.

The first integration run reached the real broker but rejected four synthetic fixtures whose timestamps used `+00:00` instead of the contract's `Z`. The fixtures now use the shared UTC formatter, and the complete rerun passed. Simão selected the event consumer phase and then confirmed the team's agreement on terminal alighting.

## Terminal alighting verification

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Zero occupancy at terminal arrival, diverted terminals, midnight and daylight-saving transitions, idempotent terminal history, migration and broker regressions | `python -m pytest -q -p no:cacheprovider --tb=short ticketing/tests/test_terminal_alighting.py ticketing/tests/test_trip_events.py ticketing/tests/test_trip_event_worker.py ticketing/tests/test_occupancy.py ticketing/tests/test_occupancy_service.py ticketing/tests/test_occupancy_worker.py ticketing/tests/test_ticketing_schema.py ticketing/tests/test_validations.py::test_fr_val_04_committed_boarding_projects_once` with isolated PostgreSQL 17 and RabbitMQ | 0 | PASS, 40 tests |
| Ticketing unit, contract, messaging and topology regressions | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py tests/test_messaging.py tests/test_broker_topology.py tests/test_event_routing.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main` | 0 | PASS, 422 tests, 68 deselected |
| Compose configuration, Ticketing lint and strict OpenSpec validation | `docker compose --env-file .env.example config -q`; `python -m ruff check ticketing`; `openspec validate --all --strict` | 0, 0, 0 | PASS, including 15 OpenSpec items |

The local Windows PostgreSQL run encountered intermittent disconnects. Its daylight-saving test also exposed an ambiguous local-clock equality assertion. The cutoff and history comparisons now use UTC, and the full integration selection passed on Docker PostgreSQL 17, the deployment major version. The terminal observation is an estimate based on expected arrival. No measured intermediate-stop alighting is introduced.

## Verification against main

The branch was fast-forwarded to `a31162b` before publication. No differences affected the Ticketing implementation. The Ticketing guide was aligned with the actual per-trip backfill and current occupancy calculation.

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Ticketing, contract, messaging and routing regressions on the updated base | Rerun the unit and contract selection above with `EVENT_CONTRACT_BASE_REF` set to `a31162b` (full SHA) | 0 | PASS, 430 tests, 68 deselected |
| Occupancy integration and shared migration checks on the updated base | Rerun the terminal integration selection above with `tests/integration/test_migrations.py` appended | 1 | FAIL. 57 tests passed. Two PostgreSQL disconnects interrupted rollback checks, rerun below. |
| Roll back and reapply all three components' migrations | `python -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_migrations.py::test_nfr_dep_08_rollback_then_apply_leaves_same_tables` against isolated PostgreSQL 17 | 0 | PASS, 3 tests |

## Review follow-up

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| Ticketing unit and contract coverage, including reconnect after an unexpected worker error | `python -m pytest -q -p no:cacheprovider --tb=short -m "not integration" ticketing/tests tests/test_contracts.py tests/test_data_retention.py` with `EVENT_CONTRACT_BASE_REF` set to `git rev-parse origin/main` | 0 | PASS, 350 tests |
| Migration compatibility for historical validation data and snapshot writes from the previous image | CI Backend Quality & Tests runs `test_nfr_dat_01_validation_migration_preserves_history` and `test_nfr_dat_01_terminal_migration_preserves_history` against PostgreSQL | — | DEFERRED to PR #139 CI. The local Docker engine was unavailable. |
