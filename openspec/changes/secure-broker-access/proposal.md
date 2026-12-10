# Proposal

## Why

Every broker client shares one RabbitMQ user: `metro`, the broker administrator created from `RABBITMQ_DEFAULT_USER`.
Core's outbox relay, ticketing's trip consumer, notification's worker and the dead-letter replay tool all connect as
it, so any of them can read another consumer's queue, publish core events, or delete the topology. The broker also
sits on the same `app` network as the web container, the three APIs and Grafana, and the development deployment runs
with the broker password committed in `.env.example` (`metro_dev_password`). Issue #67 asks that the broker run
safely in development and production before the final delivery (2026-12-11): credentials injected at deployment,
one least-privilege user per service, the broker reachable only from the internal network, and separate
development and production brokers and credentials.

Requirements: NFR-SEC-02 (Must), NFR-SEC-05 (Should), NFR-DEP-02 (Must), NFR-DEP-05 (Must)

## What Changes

- One broker user per client, each limited to the exchanges and queues it uses: `core` publishes to
  `core.events.v1` only; `ticketing` reads `ticketing.core-events.v1` only; `notification` reads
  `notification.core-events.v1` and publishes to `notification.retry` only; `dlq-replay` reads the two dead-letter
  queues and publishes to the default exchange only. None of them can declare, change or delete topology, or use
  the management API. The administrator user is kept only for loading the definitions and for operators.
- The permissions are committed in `infra/rabbitmq/definitions.json`; the passwords are not. The existing
  `rabbitmq-definitions` step creates or updates each user from its password in the environment before loading the
  definitions, so changing a password in the env file and redeploying rotates it.
- **BREAKING (deployment configuration):** the shared `RABBITMQ_URL` variable is replaced by
  `RABBITMQ_CORE_PASSWORD`, `RABBITMQ_TICKETING_PASSWORD`, `RABBITMQ_NOTIFICATION_PASSWORD` and
  `RABBITMQ_DLQ_REPLAY_PASSWORD`. Compose builds each service's `RABBITMQ_URL` from its own password and refuses
  to start without it. The production VM's `.env` must gain the four values before this change is merged.
- `.env.example` keeps placeholders only for every broker password. The development deployment generates fresh
  broker passwords in each run, as it already does for the access-token key pair (ADR-008); `make dev-keys` fills
  missing or placeholder broker passwords in a local `.env`.
- The broker moves to its own Compose network, marked `internal`, joined only by the broker, the definitions
  loader, `core-worker`, `ticketing`, `notification-worker`, the replay tool and Prometheus. It publishes no host
  port, so neither the host's network nor the web container, the core or notification APIs, or Grafana can reach
  it.
- Notification's worker checks its queue passively instead of declaring it, so it needs no `configure` right.
- The DLQ replay tool runs as its own one-off Compose service with the `dlq-replay` user instead of borrowing
  core-worker's credentials.
- The development deployment checks that the broker refuses each service user outside its permissions and is
  unreachable from the host and from a container outside the broker network.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-foundation`: adds requirements for per-client broker credentials with least privilege (the replay tool
  included), broker passwords supplied only by the deployment environment, and a broker restricted to an internal
  network.
- `delivery-pipeline`: the development deployment generates its broker passwords per run like its key pair, and a
  new requirement keeps the development and production brokers separate in host, data and credentials, with a
  production deploy that fails and rolls back when a broker password is missing.

## Impact

- **Owner:** the broker and its definitions are platform infrastructure (`infra/rabbitmq/`), with core as the only
  producer. Every broker client is affected: core (`core-worker`), ticketing (its `trip-events` consumer),
  notification (`notification-worker`) and the shared replay tool (`shared/platform_common/dlq_replay.py`).
- **Code:** `notification/worker.py` (passive queue check). No change to core's or ticketing's code: each still
  reads `RABBITMQ_URL`.
- **Infrastructure:** `infra/rabbitmq/definitions.json` (permissions), `infra/rabbitmq/load-definitions.sh` (user
  provisioning and password checks), `docker-compose.yml` (per-service URLs, `broker` internal network, `dlq-replay`
  service), `docker-compose.integration.yml` (host ports for local tests only), new
  `infra/deploy/check-broker-access.sh`, `infra/dev_keys.py`, `.env.example`, `Makefile`.
- **CI/CD:** `.github/workflows/ci-cd.yml`: generated broker passwords in the development deployment, broker
  isolation and permission checks in its probes, test broker users in the backend job. `deploy-production` treats a
  failed `docker compose up` (for example a missing broker password) like failed probes and rolls back; today the
  job's `set -e` exits before its rollback, leaving the VM's checkout on the failed commit.
- **Contracts and events:** none. No event, queue, binding or routing key changes; `contracts/` is untouched.
- **Migrations:** none. The broker volume is kept; the new users are added next to the existing administrator.
- **Tests:** static configuration tests (`tests/test_broker_topology.py`, `tests/test_deployment_config.py`,
  `tests/test_notification_deployment.py`, `tests/test_dlq_replay.py`), a real-broker permission test
  (`core/tests/integration/`), notification worker unit tests, and the development deployment probes.
- **Documentation:** new `docs/adr/015-broker-access-control.md`; ADR-008 gains an "Extended by" link;
  `docs/broker-topology.md`, `docs/broker-operations.md` (replay command, rotation) and `README.md` (local setup).
- **Deployment:** the VM's `/opt/metroisjustabus/.env` needs the four new broker passwords before merge. The
  broker container is recreated once on its new network, a short outage that the outbox and durable queues absorb.
