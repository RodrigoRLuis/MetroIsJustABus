# MetroIsJustABus

Automated Software Engineering Course Project 2026/2027.

## Platform foundation

The foundation contains four independently buildable application components:

- `web`: React/TypeScript passenger and staff application shell.
- `core`: Flask service for core-owned network and account data.
- `ticketing`: Flask service for ticketing-owned data and the core trip read model.
- `notification`: Flask API/worker boundary for notification-owned data.

Core, ticketing, and notification each own a separate PostgreSQL database. Core publishes durable
events through RabbitMQ; ticketing and notification consume their own queues. The only synchronous
backend-to-backend path is ticketing's bounded trip backfill request to core.

## Local development

Copy `.env.example` to `.env` when local overrides are required. The checked-in example contains
development-only values and must not be used for production secrets.

Start the complete local topology:

```text
docker compose --env-file .env.example up --build
```

Check `http://localhost:8000/health`, `http://localhost:8001/health`, and
`http://localhost:8002/health`. Each service also exposes `/version`.

Run the foundation tests and checks:

```text
python -m pytest
python -m ruff check shared core ticketing notification tests
docker compose --env-file .env.example config
```

To discard local database and broker state, stop the topology and remove its named volumes:

```text
docker compose --env-file .env.example down -v
```

Migrations in each backend's `migrations/` directory are additive and must not be edited after
they reach `main`. Feature changes must add their contracts under `contracts/` before implementing
the corresponding producer or consumer.

Ticketing applies its versioned SQL migrations before serving HTTP, including on
existing database volumes. To apply them explicitly inside the service image:

```text
docker compose --env-file .env.example run --rm ticketing python -m ticketing.migrate
```

See [ticket types](docs/ticket-types.md) for catalogue contracts, independent test
commands, database recovery and the unresolved Core JWT integration dependency.
