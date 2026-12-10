# Design

## Context

See proposal.md - Why. Current state, as found in the repository on 2026-12-10:

- RabbitMQ (`rabbitmq:4-management-alpine`) creates one user at first boot from `RABBITMQ_DEFAULT_USER` /
  `RABBITMQ_PASSWORD`. That user has the `administrator` tag and `.* .* .*` on vhost `/`. The one-off
  `rabbitmq-definitions` step (`infra/rabbitmq/load-definitions.sh`) posts `definitions.json` to the management API
  as that user. The definitions hold topology only: no users, no permissions.
- Every client connects with the same `RABBITMQ_URL` (`amqp://metro:...`): `core-worker`, the `ticketing` container
  (its `trip-events` thread, started by `python -m ticketing.app` when `RABBITMQ_URL` is set) and
  `notification-worker`. Operators run `platform_common.dlq_replay` inside `core-worker` (`docs/broker-operations.md`).
- What each client does on the broker (from the code):

  | Client | AMQP operations |
  |---|---|
  | `core-worker` (`core/messaging.py`) | publish to `core.events.v1`, mandatory, with confirms |
  | ticketing (`ticketing/trip_event_worker.py`) | passive declare and consume `ticketing.core-events.v1`; ack, nack, reject |
  | `notification-worker` (`notification/worker.py`) | **non-passive** `queue_declare(durable=True)` of `notification.core-events.v1`; consume; publish to `notification.retry` with confirms |
  | `dlq_replay` (`shared/platform_common/dlq_replay.py`) | passive declare and `basic_get` of `<consumer>.core-events.v1.dlq`; publish to the default exchange with confirms |

  Dead-lettering and the retry queues' expiry are done by the broker through policies and need no client right.
- The broker publishes no host port (asserted by `tests/test_broker_topology.py`), but it shares the single `app`
  bridge network with web, the APIs, the databases and the observability stack. Prometheus scrapes its unauthenticated
  metrics port 15692.
- `.env.example` holds working development broker credentials (`metro_dev_password`), and the development deployment
  (`container-build-and-deploy-check`) runs with them. It already generates its JWT key pair per run (ADR-008).
- `deploy-production` runs under `set -euo pipefail`. A failing `docker compose up` (a required variable missing)
  exits before the rollback branch, after the checkout and `GIT_COMMIT` were already moved to the new commit.

## Goals / Non-Goals

**Goals:**

- A compromised or buggy client can only do on the broker what it already does.
- No broker password, or password hash, in git; every environment supplies its own.
- The broker answers only containers that need it.
- No code change in core or ticketing, and none in the event path: queues, bindings, routing and contracts stay.

**Non-Goals:**

- TLS on AMQP inside the host (see TD-006). External traffic and NFR-SEC-03 are not touched.
- The committed development database passwords in `.env.example`. They are the same class of problem, but outside
  issue #67's scope; see Open Questions.
- A VM firewall, or anything else configured outside the repository.
- Removing users that are no longer in the configuration: a renamed user is removed by hand (documented).

## Decisions

### TD-001: One broker user per client, permissions committed in the definitions ([ADR-016](../../../docs/adr/016-broker-access-control.md))

**Requirements:** NFR-SEC-05, NFR-SEC-02.

Four client users on vhost `/`, no tags (so no management API access), with these RabbitMQ permission patterns:

| User | configure | write | read |
|---|---|---|---|
| `core` | `^$` | `^core\.events\.v1$` | `^$` |
| `ticketing` | `^$` | `^$` | `^ticketing\.core-events\.v1$` |
| `notification` | `^$` | `^notification\.retry$` | `^notification\.core-events\.v1$` |
| `dlq-replay` | `^$` | `^amq\.default$` | `^(ticketing\|notification)\.core-events\.v1\.dlq$` |

`^$` grants nothing. Passive declares, `basic.qos`, acks, nacks and rejects need no right. RabbitMQ ties
`queue.purge` to the read right, so a consumer can purge the queue it reads, and only that one (verified,
review.md 2.1). This cannot be separated from consuming, and adds nothing: a client that may read a queue can
already empty it by consuming and acknowledging. Declaring (non-passively), deleting and binding stay refused for
every client. The administrator
(`RABBITMQ_DEFAULT_USER`) keeps its rights and is used only by the definitions loader and by operators.
Ticketing gets no write right because it does not publish retries yet; when its consumer gains the retry path of
notification, that change adds `^ticketing\.retry$`.

The permissions go into `infra/rabbitmq/definitions.json` (`permissions` array), next to the topology they refer to,
so they are reviewed and tested as one file. This sets a project-wide rule for every later broker client, so it is
recorded as ADR-016.

`dlq-replay`'s write on `amq.default` lets it publish to any queue by name. That is what replay needs (to each
consumer's primary queue) and the tool is run only by operators on the VM; the narrower alternative would be a
replay exchange per consumer, a topology change out of proportion to the risk.

Alternatives considered:
- **Keep the shared administrator:** fails the issue's least-privilege criterion; any client can purge or delete
  another's queue.
- **One vhost per consumer:** isolates more, but `core.events.v1` must reach both consumers, which across vhosts
  needs shovels or federation: more topology and moving parts for the same result.
- **Client certificates (x509) instead of passwords:** needs TLS and a CA to run and rotate; rejected with TD-006.

### TD-002: The definitions loader provisions users from the environment

**Requirements:** NFR-SEC-02, NFR-DEP-05.

When it posts `definitions.json`, `load-definitions.sh` adds a `users` array to the posted document, one entry per
client user (`{"name": ..., "password": ..., "tags": ""}`), with the password read from
`RABBITMQ_<CLIENT>_PASSWORD`. RabbitMQ imports users before permissions, so the committed permissions refer to users
that exist (a permission for a missing user is rejected with `no_such_user`, review.md 2.3). The document with
passwords exists only in a mode-600 temporary file inside the one-off container, deleted on exit. The import is
additive, so the administrator is untouched. The RabbitMQ image has only BusyBox `wget`, which cannot send the `PUT`
of `/api/users`; the import is the same `POST` the step already makes (review.md 2.2). Each import sets the password
again, so rotating a password is: change the env file, redeploy (or
`docker compose run --rm rabbitmq-definitions`), and restart the client, which Compose does because its URL
changed. The step stays one Compose service and one CI step, and the deploy already gates on its exit code
(`delivery-pipeline` requirement "Deployment waits for the broker and event workers").

Before any HTTP call the script checks every password and exits non-zero naming the variable, never the value,
when one is empty, starts with `replace-with-` (the `.env.example` placeholders), or, for a client password, is
under 16 characters or holds a character outside `A-Za-z0-9._~-`. That last rule is what makes TD-003 safe, and it
also keeps the JSON body free of characters that need escaping. The administrator password is not put in a URL, so
only the empty and placeholder rules apply to it, which keeps the existing production value valid.

Users and permissions live in the `rabbitmq-data` volume, like the topology, so they survive broker restarts.

Alternatives considered:
- **Users in `definitions.json` with `password_hash`:** commits a crackable hash, and each environment needs a
  different one, so it could not be committed anyway.
- **Import the definitions at broker boot:** already rejected in the broker topology change: RabbitMQ then skips
  creating the administrator from the environment.
- **A custom entrypoint running `rabbitmqctl add_user`:** a custom image or wrapper around the official entrypoint,
  and it would run before the node is ready; the management API step already handles readiness and retries.

### TD-003: Compose builds each client's `RABBITMQ_URL` from its own password

**Requirements:** NFR-SEC-02, NFR-DEP-05.

`docker-compose.yml` gives each client
`RABBITMQ_URL: amqp://<user>:${RABBITMQ_<CLIENT>_PASSWORD:?set RABBITMQ_<CLIENT>_PASSWORD in the env file}@rabbitmq:5672/`.
The services keep reading `RABBITMQ_URL`, so core and ticketing need no code change. One variable per secret means
the URL and the provisioned password can never disagree, and `:?` makes every Compose command fail, naming the
variable, when one is missing. The shared `RABBITMQ_URL` variable leaves `.env.example`.

Alternatives considered:
- **One full URL variable per client, plus the password for provisioning:** the current pattern. Two copies of each
  secret that must match by hand, as the existing `RABBITMQ_URL`/`RABBITMQ_PASSWORD` pair must.
- **URL-encoding the password:** Compose interpolation cannot encode, hence the character rule of TD-002.

### TD-004: Notification's worker checks its queue passively

**Requirements:** NFR-SEC-05.

`notification/worker.py` changes `queue_declare(queue, durable=True)` to `queue_declare(queue, passive=True)`, as
ticketing already does. A non-passive declare needs `configure` on the queue, which would also allow deleting it.
The topology is owned by the definitions (requirement "Per-consumer event routing"), and the worker already starts
only after `rabbitmq-definitions` succeeded, so the queue exists. A missing queue now fails the worker's start with
`NOT_FOUND`, which its existing broker-error path logs and retries.

Alternative considered: **grant `configure` on `^notification\.core-events\.v1$`** — no code change, but the worker
could delete its queue and the topology bound to it.

### TD-005: A `dlq-replay` Compose service with its own user

**Requirements:** NFR-SEC-05, NFR-SEC-02.

A new service `dlq-replay` runs the core image with entrypoint `python -m platform_common.dlq_replay`, on the broker
network only, with the `dlq-replay` user's URL, under the Compose profile `tools` so `up` never starts it.
Operators run `docker compose --env-file .env run --rm dlq-replay --consumer notification [--replay]`. Without this,
`core-worker`'s `core` user could no longer read a DLQ. The tool's code does not change.

Alternatives considered:
- **Run it as the administrator:** puts the administrator password into a URL, which TD-002's character rule would
  then have to cover, and the existing production value may not satisfy it.
- **Give `core` read on the DLQs:** core's relay would then be able to consume consumer queues, the opposite of the
  goal.

### TD-006: The broker on its own internal network

**Requirements:** NFR-SEC-05, NFR-DEP-05.

A second Compose network `broker` with `internal: true`. `rabbitmq` and `rabbitmq-definitions` join only `broker`;
`core-worker`, `ticketing`, `notification-worker` and `dlq-replay` join `app` and `broker`; `prometheus` joins both
to keep scraping port 15692. Web, the core and notification APIs, the databases, the migration steps, Grafana,
Loki, Alloy and Alertmanager stay on `app` only, so the name `rabbitmq` does not resolve for them. `internal` gives
the broker no route off the host, and Docker does not publish ports of a container on an internal network only,
so a stray `ports:` line could not expose it either.

`internal` alone still lets the Docker host itself reach the broker on its container IP, because the host has
the network's gateway address (found in review of PR #177; review.md 4.5). The network therefore also sets
`driver_opts: com.docker.network.bridge.inhibit_ipv4: "true"`: the host gets no address on it, and the containers on
it still reach each other by name. The network is new in this change, so the option needs no migration.

`docker-compose.integration.yml` (host-run tests only) overrides the network with `internal: false` and
`inhibit_ipv4: "false"` so its `127.0.0.1` ports keep working; normal deployments never include it (already
documented).

Alternatives considered:
- **No published port only (current):** every container on the host, Grafana and web included, can open AMQP and
  the management API.
- **A VM firewall rule:** not in the repository, so not reproducible or tested (NFR-DEP-03), and it does not stop
  other containers.
- **TLS on AMQP:** NFR-SEC-05 asks for authenticated *or* internal communication; this change gives both. TLS inside
  one host adds certificates to issue and rotate for traffic that never leaves the Docker network.

### TD-007: Development broker passwords generated per run; placeholders committed

**Requirements:** NFR-SEC-02, NFR-DEP-02, NFR-DEP-05.

- `.env.example` keeps `RABBITMQ_DEFAULT_USER=metro` (a name, not a secret) and sets `RABBITMQ_PASSWORD` and the four
  client passwords to `replace-with-...` placeholders. TD-002 makes a deployment with placeholders fail.
- The development deployment's existing secret step also generates the five passwords with `openssl rand -hex 16`,
  masks them, and writes them to `$GITHUB_ENV`, which takes priority over `--env-file .env.example` (ADR-008). They
  die with the runner, like the key pair, and `down -v` removes the broker volume.
- The backend job's test broker keeps its fixed `test` administrator: it is a service container that lives only
  for the job and holds no deployment data. Its `Load declarative RabbitMQ definitions` step generates throwaway
  client passwords inline, and the permission tests provision their own users with fresh `secrets.token_hex`
  passwords through the same script. `make test-integration` does the same.
- `infra/dev_keys.py` (`make dev-keys`) also fills each broker password that is missing or still a placeholder with
  `secrets.token_hex(16)`, and never replaces a value already set, so rerunning it to rotate the JWT pair (including
  on the VM, per ADR-008) leaves broker passwords alone.
- Production: the four client passwords are added to `/opt/metroisjustabus/.env` by the VM administrators, as for
  every production secret (ADR-008). Nothing is stored in GitHub.

Alternatives considered:
- **Keep working development passwords in `.env.example`:** fails the issue's criterion "no broker password is
  committed", and anyone could run a stack with known credentials.
- **GitHub environment secrets for development:** already rejected by ADR-008 (forks, rotation, nothing to protect).

### TD-008: Broker access checked in the development deployment; failed `up` rolls back in production

**Requirements:** NFR-SEC-05, NFR-DEP-02, NFR-DEP-06.

A new step after the health probes in `container-build-and-deploy-check` runs `infra/deploy/check-broker-access.sh`:

1. From the runner (the host): TCP connections to `127.0.0.1:5672`, `15672` and `15692` must fail.
2. From the `core` API container (`app` only): resolving `rabbitmq` must fail.
3. Inside `core-worker` (stdin script, `docker compose exec -T core-worker python -`): the `core` user's attempt to
   consume `notification.core-events.v1` must end in `ACCESS_REFUSED`, and its management API call must return 401.
4. In `prometheus`: `up{job="rabbitmq"}` must be 1 within 30 s, proving the metrics path survived the network split.

Any check that finds the broker reachable or a right granted fails the deployment. The full permission matrix is
covered by integration tests against a real broker (tasks, group 2), so the deploy check stays short.

In `deploy-production`, the release becomes `if docker compose --env-file .env up --build -d --remove-orphans &&
probe "$commit"; then`. A failing `up`, such as a missing broker password, now takes the existing rollback branch
instead of exiting under `set -e`. Compose names the missing variable and never prints values. The production probe
itself is unchanged: `rabbitmq-definitions` exiting 0 and both workers healthy already prove the users work.

Alternatives considered:
- **Run the access checks in production too:** they would add a broker client with the `core` credentials on every
  deploy, and production uses the same Compose file, so development already proves the configuration.
- **Pre-flight `docker compose config` before `git reset` in production:** catches only missing variables, not other
  `up` failures, and duplicates what the rollback branch handles.

### Cross-component interactions

No new communication path. The existing ones change only in who they authenticate as:

| Path | Sync/async | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| core-worker → broker | async publish (NFR-COM-02) | `contracts/events/` (unchanged) | 2 s per attempt; 1, 2, 4, 8 s then every 8 s (unchanged) | events wait in the outbox; an authentication refusal is a broker error on the same path | consumers deduplicate on `event_id` | outbox (Invariant 6) |
| broker → ticketing, notification | async consume | unchanged | each worker's existing backoff | events wait in durable queues; a refused login is retried like an unreachable broker | unchanged | ack after commit |
| dlq-replay → broker | operator-run | unchanged | one attempt, exits 1 | exits 1, nothing removed | replay is idempotent | confirm before removal |

### Data

The broker users and permissions are platform data in the `rabbitmq-data` volume, owned by the broker. No database
migration. Lifecycle: a user lives as long as the volume and is updated on every deploy; a user removed from the
configuration stays until an operator deletes it (`rabbitmqctl delete_user`). No personal data is involved.

### TD-009: The broker keeps a fixed node name

Serves NFR-REL-04, NFR-REL-02, NFR-DEP-05.

Found in review of PR #177 (review.md 4.4). RabbitMQ keeps its data under its node name, `rabbit@<hostname>`, and
the Compose service set no hostname, so Docker gave each container its short ID. Recreating the container, which
TD-006's network change does on every environment, started a broker with empty queues while the previous node's
data stayed unread in the volume; the definitions step then recreated the topology and users, so every healthcheck
passed. The `rabbitmq` service now sets `hostname: ${RABBITMQ_HOSTNAME:-rabbitmq}`:

- New environments, CI and local stacks use `rabbitmq`, stable across every later recreation.
- An environment whose broker ran before this change sets `RABBITMQ_HOSTNAME` to its current container's hostname
  (`docker inspect -f '{{.Config.Hostname}}' <container>`), so the recreated broker reads the same data. Production
  does this before the merge (Migration Plan step 1).

Alternatives:

- **`hostname: rabbitmq` only, after draining every queue:** rejected by the team (2026-12-10). It depends on a
  manual check at deploy time, and events arriving between the check and the deploy, or waiting in a DLQ, would be
  hidden.
- **Moving the old node's data directory to the new name:** rejected. It edits the broker's internal storage by hand.

A rollback runs the previous commit's Compose file, which may set no hostname. `deploy-production` (the workflow of
the commit being deployed) therefore runs the rollback with an override in `$RUNNER_TEMP` that sets
`services.rabbitmq.hostname: ${RABBITMQ_HOSTNAME}`, so a rolled-back broker keeps the node name and its queued events.
Before changing anything, `deploy-production` also fails when the VM's `.env` has no `RABBITMQ_HOSTNAME`, so a
forgotten setting cannot silently start an empty broker.

## Risks / Trade-offs

- [The VM's `.env` lacks the new passwords when the change merges] → every Compose command fails; with TD-008 the
  deploy rolls back to the last healthy commit, which still uses `RABBITMQ_URL`. The PR description says the four
  values must be added first (ADR-008 rule).
- [`definitions.json` posted with permissions for a user that does not exist, e.g. if a later change adds a user to
  the definitions but not to the loader] → RabbitMQ rejects the import and the step fails the deploy. A static test
  checks that the loader's user list and the definitions' permissions name the same users.
- [Ticketing starts before its user exists, since it does not wait for `rabbitmq-definitions`] → it is refused and
  retries with its existing backoff; its API never depended on the broker. Making it wait would tie ticketing's
  availability to the broker (Invariant 7).
- [The broker container is recreated on its new network during the first deploy] → a short broker outage; the
  outbox and durable queues absorb it, as on any broker restart.
- [`dlq-replay` can publish to any queue] → accepted, see TD-001; operator-only, on the VM.
- [The prometheus metrics port has no authentication] → reachable only on the internal network now; it exposes
  counts, not messages.

## Migration Plan

1. Before merge: a VM administrator adds `RABBITMQ_CORE_PASSWORD`, `RABBITMQ_TICKETING_PASSWORD`,
   `RABBITMQ_NOTIFICATION_PASSWORD` and `RABBITMQ_DLQ_REPLAY_PASSWORD` (each `openssl rand -hex 16`) to
   `/opt/metroisjustabus/.env`, mode 600. `RABBITMQ_URL` and `RABBITMQ_PASSWORD` stay: the first is the rollback
   target's, the second is the administrator's. The administrator also sets `RABBITMQ_HOSTNAME` to the current
   broker container's hostname (TD-009), so the recreated broker keeps its queued events.
2. Merge: `deploy-production` recreates `rabbitmq` on the `broker` network (volume kept), the loader creates the four
   users and loads the permissions, and the clients reconnect as their own users. The existing probes check it.
3. Verify on the VM: `dc exec rabbitmq rabbitmqctl list_permissions -p /` shows the four users with the patterns of
   TD-001, and `dc exec rabbitmq rabbitmqctl list_connections user` shows no client connected as `metro`.
4. After the next healthy release, remove `RABBITMQ_URL` from the VM's `.env`.

**Rollback:** automatic, to the last healthy commit (ADR-006). Its Compose file puts the broker back on `app` and
the clients on the administrator's `RABBITMQ_URL`. The new users stay in the broker, unused and harmless. That
commit sets no broker hostname; the automatic rollback adds it through an override (TD-009), so the rolled-back
broker keeps its node name and its queued events. A manual rollback must do the same
(`docs/broker-operations.md`).

## Open Questions

- Should the committed development database passwords in `.env.example` get the same treatment (placeholders,
  generated per CI run)? Same pattern as TD-007, but outside #67; proposed as a follow-up issue rather than widened
  here.
