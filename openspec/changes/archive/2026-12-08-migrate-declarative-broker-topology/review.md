# Review: migrate-declarative-broker-topology

- Claim: Declarative RabbitMQ definitions match `contracts/events/` `x-consumers`, Compose mounts `rabbitmq.conf` and `definitions.json` without `RABBITMQ_MANAGEMENT_URL` on Core, CI loads `definitions.json`, and `EventPublisher.publish` uses `mandatory=True` and publisher confirms.
- Command: `python -m pytest --noconftest tests/test_event_routing.py tests/test_broker_topology.py core/tests/test_messaging.py`
- Exit code: 0 (6 passed in 5.86s)
- Verdict: PASS
- Superseded: the Compose part of this claim (mounting `rabbitmq.conf`) no longer holds; see "Rework: definitions loaded by a one-off step" below.

- Claim: Linting passes across all Python packages, tests, and infra scripts.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
- Exit code: 0
- Verdict: PASS

- Claim: Worktree diff has no whitespace errors.
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS

- Claim: OpenSpec change artifacts pass strict validation.
- Command: `openspec validate migrate-declarative-broker-topology --strict`
- Exit code: 0
- Verdict: PASS

- Claim: Compose configuration validates cleanly with `.env.example`.
- Command: `docker compose --env-file .env.example config -q`
- Exit code: 1 (Docker CLI config access denied in local sandbox)
- Verdict: DEFERRED
- Follow up: Run `docker compose --env-file .env.example config -q` in CI (`backend-quality-and-tests`) or an elevated local Docker shell.

- Claim: Live RabbitMQ integration tests (`core/tests/integration/test_event_routing.py`) pass against the declarative broker topology.
- Command: `python -m pytest -q core/tests/integration/test_event_routing.py`
- Exit code: N/A (not run locally; no live Docker/RabbitMQ container in sandbox)
- Verdict: DEFERRED
- Follow up: Run in CI (`backend-quality-and-tests`) after `Load declarative RabbitMQ definitions`.
- Resolved: run locally in "Review follow-up" below.

## Rework: definitions loaded by a one-off step (task 1.3)

The CI deployment job failed with `container metroisjustabus-rabbitmq-1 is unhealthy`. Root cause, reproduced locally: with `definitions.local.path` configured, RabbitMQ logs `Will not seed default virtual host and user: have definitions to load` and `rabbitmqctl list_users` is empty, so the healthcheck never finds `RABBITMQ_DEFAULT_USER`. Human decision: load the definitions through the Management API in a one-off Compose step (TD-001 updated).

- Claim: Compose and CI configuration tests pass for the `rabbitmq-definitions` step, together with the routing contract and publisher tests.
- Command: `python -m pytest --noconftest -q tests/test_broker_topology.py tests/test_event_routing.py core/tests/test_messaging.py`
- Exit code: 0 (6 passed)
- Verdict: PASS

- Claim: Compose configuration validates with `.env.example` and lists `rabbitmq-definitions`.
- Command: `docker compose --env-file .env.example config -q`
- Exit code: 0
- Verdict: PASS

- Claim: A broker started without boot import passes the healthcheck with the environment user, the loader exits 0 and creates the six durable queues and 37 bindings, a second run leaves 37 bindings, and a wrong password exits 1 after the configured attempts.
- Command: `docker run rabbitmq:4-management-alpine` (broker) then `docker run --entrypoint sh ... /usr/local/bin/load-definitions.sh` on the same network, three times
- Exit code: 0, 0, 1 (as expected)
- Verdict: PASS (the local broker needed `--user 100:101 --tmpfs /var/lib/rabbitmq` because this Docker host cannot read the image's Erlang cookie, even for the plain image; that host problem is unrelated to the change)

- Claim: Lint, whitespace and spec validation pass.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`; `git diff --check`; `openspec validate platform-foundation --strict`
- Exit code: 0, 0, 0
- Verdict: PASS

- Claim: The full `docker compose up` deployment job passes in CI.
- Command: CI job `container-build-and-deploy-check` (Container Build & Development Deployment) on the pull request
- Exit code: N/A (not run locally; see the host Docker problem above)
- Verdict: DEFERRED
- Follow up: Confirm `container-build-and-deploy-check` is green on the pull request before merging.

## Merge of main after #84, #86 and #113

`main` moved event consumption from `notification` to the new `notification-worker` and added `tests/integration/test_core_to_notification_events.py`, which deleted the consumer queues and core's exchange and relied on core declaring them again. Resolution: `notification-worker` (not the `notification` API) waits for `rabbitmq-definitions`; that test now takes the queue name from the declarative bindings and purges the queues instead of deleting the broker's topology. The worker's `queue_declare(durable=True)` matches the declarative queues, which carry no arguments (dead-lettering comes from policies).

- Claim: Lint and the full test suite pass after the merge, except four tests that fail identically on a clean `origin/main` checkout on this Windows host (`openssl` through bash, and a `UnicodeDecodeError` from the non-ASCII repository path).
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`; `python -m pytest -q`; the same four tests in a worktree of `origin/main`
- Exit code: 0; 1 (681 passed, 4 failed, 297 skipped); 1 (the same 4 failed)
- Verdict: PASS (the four failures are not caused by this branch)

- Claim: `test_nfr_com_02_core_publisher_reaches_notification_worker` passes against a broker loaded with the declarative definitions.
- Command: CI job `backend-quality-and-tests`
- Exit code: N/A (skipped locally: no `TEST_RABBITMQ_URL`)
- Verdict: DEFERRED
- Follow up: Confirm it passes in CI on the pull request before merging.

## Review follow-up (task 1.4)

The PR review found that `make test-integration` never loaded the definitions, that the unroutable-event test did not go through `EventPublisher`, and that the stale catch-all and incompatible-queue scenarios had lost their tests. Observed on a real broker before writing the tests: loading the definitions over a queue with extra arguments exits 0 and leaves the queue's arguments and messages untouched; the import keeps a stale `#` binding until it is removed by hand.

- Claim: The routing integration tests, including the three failure-scenario tests, and the core-to-notification test pass against a broker loaded by `load-definitions.sh` (run from the host through `curl`, as `make test-integration` does).
- Command: `python -m pytest -m integration core/tests/integration/test_event_routing.py tests/integration/test_core_to_notification_events.py`
- Exit code: 0 (9 passed, 1 skipped: the opt-in restart test)
- Verdict: PASS

- Claim: `test_nfr_com_04_unroutable_mandatory_publish_fails` detects the loss of `mandatory=True`.
- Command: the same test with `mandatory=False` in `core/messaging.py`, then the file restored
- Exit code: 1 (1 failed, as expected)
- Verdict: PASS

- Claim: Unit tests, lint and spec validation pass.
- Command: `python -m pytest -m "not integration"`; `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`; `openspec validate platform-foundation --strict`
- Exit code: 1 (681 passed, 4 failed: the same four Windows-host failures as on `origin/main`); 0; 0
- Verdict: PASS

- Claim: The whole integration suite passes against the declaratively configured broker.
- Command: `python -m pytest -m integration`
- Exit code: N/A (stopped locally after 15 minutes of per-test database migrations)
- Verdict: DEFERRED
- Follow up: Confirm `backend-quality-and-tests` is green on the pull request before merging.

## Merge of main after #106

`main` added `test_fr_net_06_core_v2_network_events_reach_notification_worker` to `tests/integration/test_core_to_notification_events.py`, with helpers that deleted the broker's topology and imported constants this change removed from `core/messaging.py`. Resolution: keep the new test with the declarative helpers; the purge now empties every queue of the definitions, dead-letter queues included, because the new test counts dead-lettered messages. #106 changed nothing in `core/messaging.py`, `contracts/events/`, `infra/` or Compose, and its v2 events keep the routing keys bound in `definitions.json`.

- Claim: The core-to-notification tests (including the new v2 network events test) and the routing tests pass against a broker loaded by `load-definitions.sh`.
- Command: `python -m pytest -m integration tests/integration/test_core_to_notification_events.py core/tests/integration/test_event_routing.py`
- Exit code: 0 (10 passed, 1 skipped: the opt-in restart test)
- Verdict: PASS

- Claim: Lint, unit tests and Compose configuration pass after the merge.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`; `python -m pytest -m "not integration"`; `docker compose --env-file .env.example config -q`
- Exit code: 0; 1 (694 passed, 5 failed: `test_deployment_config.py`'s key step and four tests of `notification/tests/test_event_contract.py`, which fail the same way on a clean `origin/main` checkout on this Windows host); 0
- Verdict: PASS (the five failures are not caused by this branch)
