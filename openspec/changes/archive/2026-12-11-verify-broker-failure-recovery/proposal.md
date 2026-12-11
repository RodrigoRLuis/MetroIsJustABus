# Proposal

## Why

The event path is tested piece by piece, but never as the deployed system. Unit tests fake the broker for the
relay, the consumers and the worker restart logic. Integration tests use a throwaway broker with the components
running in the test process. The only test that restarts a real broker
(`test_nfr_rel_02_persistent_event_survives_broker_restart`) is opt-in and never runs in CI. Nothing yet shows
that, on the Compose stack we deploy, an event survives a broker restart or a stopped consumer, that core's relay
catches up once the broker returns, or that passengers can still consult, buy and validate while the broker is
down. Issue #68 asks for these failure and recovery tests against real containers, run automatically in CI,
before the final delivery (2026-12-11).

This change builds on `secure-broker-access` (PR #177, merged): per-client broker users, the internal `broker`
network, throwaway broker passwords in the development deployment and `infra/deploy/check-broker-access.sh`. It
reuses the standard-library API client of `seed-demo-data` (PR #184, merged), `infra/demo/client.py`.

Requirements: NFR-TST-02 (Must), NFR-TST-06 (Must), NFR-AVL-02 (Must), NFR-REL-02 (Must), NFR-AVL-04 (Should)

## What Changes

- New system-level failure and recovery tests in `tests/system/test_broker_failure_recovery.py`. They run against a
  running Compose stack through its public HTTP APIs, and stop, start and restart real containers with
  `docker compose`. They are skipped unless the Compose command of a disposable stack is given.
- **Broker restart:** an event published while its consumer is stopped waits in the queue through a broker
  restart and is delivered when the consumer returns.
- **Consumer downtime:** events published while `notification-worker`, or the `ticketing` container with its trip
  consumer, are stopped are delivered when they recover, without manual steps.
- **Publisher retry:** a staff change made while the broker is down is accepted, waits in core's outbox, and reaches
  its consumers once the broker is back.
- **Unrelated functions while the broker is down:** consultation, ticket purchase and validation succeed while
  `rabbitmq` is stopped.
- The development deployment job runs these tests on its stack after the existing checks and before teardown, so
  they run on every pull request and push. A local procedure and a `make test-system` target run them on a
  disposable stack.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: adds the requirement that the deployed event path recovers from a broker restart, consumer
  downtime and a broker outage at publish time, and that functions not depending on events stay available while the
  broker is down.
- `delivery-pipeline`: adds the requirement that the development deployment runs the failure and recovery tests on
  every run.

## Impact

- Owning components: the event path spans core (producer, outbox relay in `core-worker`), ticketing (trip consumer)
  and notification (`notification-worker`); the broker is `rabbitmq`. No production code is expected to change; a
  defect found by the tests is fixed in its owning component, with its own failure test.
- Tests: new system test level in `tests/system/` with a `system` pytest marker, skipped by default; helpers in
  `testsupport/system.py` for the stack guard, Compose control, seeding a line with trips and waiting for an outcome
  with a deadline; HTTP calls go through the web proxy with `infra/demo/client.py`.
- Contracts: none changed. The tests use the existing OpenAPI endpoints of core, ticketing and notification and the
  existing core events.
- Deployment configuration: `.github/workflows/ci-cd.yml` (a new step in `container-build-and-deploy-check`);
  `Makefile` (`test-system`); `pyproject.toml` (the `system` marker).
- Documentation: `docs/broker-topology.md` (test procedure), README (test levels).
- Builds on: PR #177 (`secure-broker-access`) and PR #184 (`seed-demo-data`), both on `main`.
