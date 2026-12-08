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

The checked-in `.env.example` contains development-only values and placeholders, and must not be
used for production secrets. Core refuses to start with its placeholder signing key, so create a
git-ignored `.env` with a local RS256 key pair first (ADR-005):

```text
make dev-keys
```

`make dev-keys` creates `.env` from `.env.example` only when it is missing. When `.env.example` gains a
variable later, for example the database and broker passwords of ADR-006, copy the new lines into your
`.env`; docker compose names any variable that is still missing.

Start the complete local topology:

```text
docker compose --env-file .env up --build
```

Check `http://localhost:8000/health`, `http://localhost:8001/health`, and
`http://localhost:8002/health`. Each service also exposes `/version`.

Run the foundation tests and checks:

```text
EVENT_CONTRACT_BASE_REF=$(git merge-base origin/main HEAD) python -m pytest
python -m ruff check shared core ticketing notification tests
docker compose --env-file .env.example config
```

Note: Plain `python -m pytest` also works locally without setting `EVENT_CONTRACT_BASE_REF`, as it automatically defaults to the `git merge-base` with `origin/main` (or `main`). In CI (`CI=true`), `EVENT_CONTRACT_BASE_REF` is required.

To discard local database and broker state, stop the topology and remove its named volumes:

```text
docker compose --env-file .env down -v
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
docker compose --env-file .env down -v
docker compose --env-file .env up --build -d
```

Check that every migrate service exited with code 0:

```text
docker compose --env-file .env ps -a core-migrate ticketing-migrate notification-migrate
docker compose --env-file .env logs core-migrate
```

Re-run the migrations of one backend, for example after adding a migration file:

```text
docker compose --env-file .env run --rm core-migrate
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

## Accounts and access tokens

Core registers passengers, logs them in and issues RS256 access tokens that live 30 minutes
(ADR-005). Core signs with `JWT_PRIVATE_KEY`; ticketing and notification verify with
`JWT_PUBLIC_KEY` through `platform_common.auth`. Core checks its key at startup and exits with an
error naming `JWT_PRIVATE_KEY`, without printing the value, when it is missing or not an RSA private
key of at least 2048 bits. Both a multi-line PEM and the one-line `\n`-escaped form that
`make dev-keys` writes are accepted.

### First staff account

Registration only creates passengers. Create the first staff account once per environment with the
email and password in `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD` (set them in `.env`;
never pass them as arguments, which end up in shell history):

```text
set -a; . ./.env; set +a
docker compose --env-file .env run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD \
  core python -m core.accounts.bootstrap_staff
```

Running it again changes nothing. It fails without changes when the email belongs to a passenger,
because it never promotes an account, and when a variable is missing.

### Signing keys per environment (ADR-008)

- Local: `make dev-keys` writes a pair into your git-ignored `.env`.
- CI development deployment: the deploy job of `.github/workflows/ci-cd.yml` generates a fresh pair
  in its first step and passes it to docker compose as shell variables, which override the
  placeholders of `.env.example`. The stack and the key are thrown away at the end of the job, so
  there is nothing to set up in GitHub, and pull requests from forks deploy the same way.
- Production (the university VM, deployed by `deploy-production` on pushes to `main`, ADR-006): the
  keys live only in the git-ignored `/opt/metroisjustabus/.env` on the VM. Before this change reaches
  `main`, a VM administrator adds a fresh pair there with
  `python infra/dev_keys.py /opt/metroisjustabus/.env`, which changes only the two key lines, and then
  runs the staff bootstrap command once. To rotate, run the same command and redeploy; tokens signed
  with the old key stop verifying and users log in again.

A missing or invalid key makes core exit at startup with an error naming `JWT_PRIVATE_KEY`, without
printing the value, so the deployment fails its health checks.
