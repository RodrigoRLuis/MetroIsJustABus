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

## Running migrations

Each backend's migrations are plain SQL files in `<component>/migrations/`, applied by
[yoyo-migrations](https://ollycope.com/software/yoyo/latest/) (ADR-004). Every `NNN_name.sql` has a
`NNN_name.rollback.sql`. The topology runs them in one-off services before the backends start:
`core-migrate`, `ticketing-migrate` and `notification-migrate` connect with the migration user
(`<COMPONENT>_MIGRATION_DATABASE_URL`), apply what is missing and exit. A backend starts only after its
migrate service exited with code 0, and then connects with its application user
(`<COMPONENT>_DATABASE_URL`), which can read and write data but cannot change the schema.

The database containers create the application users on the first start of an empty volume. After
pulling this change, reset your development volumes once:

```text
docker compose --env-file .env.example down -v
docker compose --env-file .env.example up --build -d
```

Check that every migrate service exited with code 0:

```text
docker compose --env-file .env.example ps -a core-migrate ticketing-migrate notification-migrate
docker compose --env-file .env.example logs core-migrate
```

Re-run the migrations of one backend, for example after adding a migration file:

```text
docker compose --env-file .env.example run --rm core-migrate
```

A new migration gets the next number and a rollback file, and must stay compatible with the previous
release (add first, remove in a later release). Do not use `IF NOT EXISTS` in new migrations.

Run the integration tests, which start throwaway PostgreSQL 17 and RabbitMQ 4 containers and remove
them afterwards:

```text
make test-integration
```

`make test` runs everything except the integration tests. Integration tests are skipped when
`TEST_POSTGRES_URL` or `TEST_RABBITMQ_URL` is missing, and fail instead when `CI=true`.

Generate a local RS256 key pair for access tokens into the git-ignored `.env` (ADR-005):

```text
make dev-keys
```
