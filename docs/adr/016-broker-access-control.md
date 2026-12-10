# ADR-016: Broker Access Control

- Status: Proposed
- Date: 2026-12-10
- Number: written as ADR-015; renumbered on 2026-12-10, because `main` has 015 (web end-to-end testing, #160)
- Change: `secure-broker-access` (TD-001, TD-002, TD-006), issue #67
- Builds on: ADR-008 (deployment secrets per environment), ADR-006 (production deployment)

## Context

Until this decision every broker client connected as one RabbitMQ user: the administrator that the broker creates at
first boot from `RABBITMQ_DEFAULT_USER` and `RABBITMQ_PASSWORD`. Core's outbox relay, ticketing's trip consumer,
notification's worker and the dead-letter replay tool could therefore each read another consumer's queue, publish
core events, or delete the topology. The broker also shared the `app` network with web, the APIs and Grafana, and
the development deployment ran with a broker password committed in `.env.example`.

NFR-SEC-05 asks for authenticated or internal service-to-service communication. NFR-SEC-02 forbids committed
secrets. NFR-DEP-02 and NFR-DEP-05 require separate credentials per environment, managed explicitly. Every later
broker client is affected, so the rules are recorded here as a project-wide decision.

## Decision

1. **One broker user per client, least privilege.** Each client connects as its own user, with no tags (so no
   management API) and permissions on vhost `/` limited to what it does:

   | User | configure | write | read |
   |---|---|---|---|
   | `core` | `^$` | `^core\.events\.v1$` | `^$` |
   | `ticketing` | `^$` | `^$` | `^ticketing\.core-events\.v1$` |
   | `notification` | `^$` | `^notification\.retry$` | `^notification\.core-events\.v1$` |
   | `dlq-replay` | `^$` | `^amq\.default$` | `^(ticketing\|notification)\.core-events\.v1\.dlq$` |

   No client may configure topology: queues, exchanges and bindings belong to `infra/rabbitmq/definitions.json`.
   Clients check queues passively. The administrator is used only by the definitions loader and by operators.
2. **Permissions committed, passwords not.** The permissions are part of `infra/rabbitmq/definitions.json`. The
   passwords come from the environment (`RABBITMQ_CORE_PASSWORD`, `RABBITMQ_TICKETING_PASSWORD`,
   `RABBITMQ_NOTIFICATION_PASSWORD`, `RABBITMQ_DLQ_REPLAY_PASSWORD`). The `rabbitmq-definitions` step adds each
   user, with its password from the environment, to the definitions it posts to the management API, so a changed
   password takes effect on the next deploy. It refuses placeholders, and client passwords that are short or not safe in a URL, naming the
   variable and never its value. Compose builds each client's `RABBITMQ_URL` from its own password.
3. **The broker on an internal network.** The broker is attached only to the Compose network `broker`, marked
   `internal`, and publishes no port. Only its clients, the loader and Prometheus join that network.
4. **Separate values per environment**, as ADR-008 decides for every secret: the development deployment generates
   the broker passwords in each run; production keeps them in the VM's `.env`; `make dev-keys` fills a local `.env`.

A new broker client gets its own user, its own password variable and its own permission entry, in the same change
that adds the client.

## Consequences

- A faulty or compromised client can only do on the broker what it already does. The broker refuses anything else
  with `ACCESS_REFUSED`.
- No broker password or password hash is in git. A production deploy without one of the passwords fails before any
  container changes and is rolled back (ADR-006).
- Rotating a client password is: change it in the env file and redeploy.
- A user removed from the configuration stays in the broker until an operator deletes it
  (`rabbitmqctl delete_user`).
- A client may purge the queue it reads, because RabbitMQ grants `queue.purge` with the read right. That adds
  nothing to what consuming already allows; purging any other queue is refused.
- `dlq-replay` may publish to any queue by name through the default exchange, which replay needs. It is run only by
  operators on the VM.
- The broker's metrics port has no authentication; it is reachable only on the internal network.
- Moving the broker to its network recreates its container. The broker therefore keeps a fixed hostname,
  `RABBITMQ_HOSTNAME` (default `rabbitmq`), because RabbitMQ stores its data under `rabbit@<hostname>`; production
  keeps its previous container hostname so its queued events survive the move, a rollback keeps it through an
  override, and a production deploy fails without it (design TD-009).
- `internal` does not stop the Docker host itself from reaching a container's IP, so the broker network also sets
  `inhibit_ipv4`: the host has no address on it (design TD-006).

## Alternatives

- **Keep the shared administrator:** any client can purge or delete another's queue.
- **One vhost per consumer:** core's exchange must reach both consumers, which across vhosts needs shovels or
  federation.
- **Users with `password_hash` in `definitions.json`:** commits a crackable hash, and each environment needs its own.
- **Client certificates and TLS on AMQP:** a CA and certificates to run and rotate for traffic that never leaves the
  host's Docker network. NFR-SEC-05 is met by authentication plus the internal network.
- **A VM firewall instead of an internal network:** not in the repository, so not reproducible (NFR-DEP-03), and it
  does not stop other containers on the host.
