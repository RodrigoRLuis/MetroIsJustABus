.PHONY: test test-integration test-system test-performance lint validate compose-up compose-down dev-keys demo-seed

PYTHON_SOURCES := shared core ticketing notification tests testsupport conftest.py infra

# Throwaway containers for `make test-integration`; host ports avoid clashing with the compose topology.
TEST_PG_CONTAINER ?= metro-test-postgres
TEST_MQ_CONTAINER ?= metro-test-rabbitmq
TEST_PG_PORT ?= 55432
TEST_MQ_PORT ?= 55672
TEST_MQ_MANAGEMENT_PORT ?= 55673
# A throwaway broker client password per run (secure-broker-access TD-007): never a committed value.
TEST_MQ_SECRET = python -c "import secrets; print(secrets.token_hex(16))"

test:
	python -m pytest -m "not integration"

test-integration:
	@set -e; \
	trap 'docker rm -f $(TEST_PG_CONTAINER) $(TEST_MQ_CONTAINER) >/dev/null 2>&1 || true' EXIT; \
	docker run -d --rm --name $(TEST_PG_CONTAINER) -e POSTGRES_PASSWORD=postgres \
	  -p 127.0.0.1:$(TEST_PG_PORT):5432 postgres:17-alpine >/dev/null; \
	docker run -d --rm --name $(TEST_MQ_CONTAINER) -e RABBITMQ_DEFAULT_USER=test \
	  -e RABBITMQ_DEFAULT_PASS=test -p 127.0.0.1:$(TEST_MQ_PORT):5672 \
	  -p 127.0.0.1:$(TEST_MQ_MANAGEMENT_PORT):15672 rabbitmq:4-management-alpine >/dev/null; \
	for i in $$(seq 60); do \
	  docker exec $(TEST_PG_CONTAINER) pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && break; \
	  [ $$i -eq 60 ] && { echo "PostgreSQL did not become ready"; exit 1; }; sleep 1; \
	done; \
	for i in $$(seq 60); do \
	  docker exec $(TEST_MQ_CONTAINER) rabbitmq-diagnostics -q check_port_connectivity >/dev/null 2>&1 && \
	    curl --fail --silent --user test:test http://127.0.0.1:$(TEST_MQ_MANAGEMENT_PORT)/api/overview >/dev/null 2>&1 && break; \
	  [ $$i -eq 60 ] && { echo "RabbitMQ did not become ready"; exit 1; }; sleep 1; \
	done; \
	RABBITMQ_DEFAULT_USER=test RABBITMQ_DEFAULT_PASS=test \
	RABBITMQ_MANAGEMENT_URL=http://127.0.0.1:$(TEST_MQ_MANAGEMENT_PORT)/api \
	RABBITMQ_DEFINITIONS_FILE=infra/rabbitmq/definitions.json \
	RABBITMQ_CORE_PASSWORD=$$($(TEST_MQ_SECRET)) RABBITMQ_TICKETING_PASSWORD=$$($(TEST_MQ_SECRET)) \
	RABBITMQ_NOTIFICATION_PASSWORD=$$($(TEST_MQ_SECRET)) RABBITMQ_DLQ_REPLAY_PASSWORD=$$($(TEST_MQ_SECRET)) \
	sh infra/rabbitmq/load-definitions.sh; \
	TEST_POSTGRES_URL=postgresql://postgres:postgres@127.0.0.1:$(TEST_PG_PORT)/postgres \
	TEST_RABBITMQ_URL=amqp://test:test@127.0.0.1:$(TEST_MQ_PORT)/ \
	RABBITMQ_URL=amqp://test:test@127.0.0.1:$(TEST_MQ_PORT)/ \
	RABBITMQ_MANAGEMENT_URL=http://127.0.0.1:$(TEST_MQ_MANAGEMENT_PORT)/api \
	python -m pytest -m integration

# Failure and recovery of the event path (verify-broker-failure-recovery TD-008): starts a disposable stack
# from the local .env, creates its own staff account with a password generated for the run, runs the system
# tests, which stop and start its containers, and removes the stack with its volumes. The stack publishes
# the usual ports (8080, 8000-8002, 3000), which must be free. `up` gets up to three attempts: on a slow
# first boot the broker's healthcheck can create its Erlang cookie before the broker does, the broker then
# needs its restart policy, and the workers are unhealthy until they reconnect (TD-008).
SYSTEM_COMPOSE ?= docker compose --env-file .env -p metro-system
SYSTEM_BASE_URL ?= http://127.0.0.1:8080
test-system:
	@set -e; \
	trap '$(SYSTEM_COMPOSE) down -v >/dev/null 2>&1 || true' EXIT; \
	for attempt in 1 2 3; do \
	  $(SYSTEM_COMPOSE) up -d --build --wait --wait-timeout 300 && break; \
	  [ $$attempt -lt 3 ] || exit 1; \
	done; \
	email="system-staff-$$(python -c 'import uuid; print(uuid.uuid4())')@example.org"; \
	password="$$($(TEST_MQ_SECRET))"; \
	STAFF_BOOTSTRAP_EMAIL="$$email" STAFF_BOOTSTRAP_PASSWORD="$$password" \
	  $(SYSTEM_COMPOSE) run --rm --no-deps -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD \
	  core python -m core.accounts.bootstrap_staff; \
	SYSTEM_TEST_COMPOSE="$(SYSTEM_COMPOSE)" SYSTEM_TEST_DISPOSABLE_STACK=yes \
	SYSTEM_TEST_BASE_URL="$(SYSTEM_BASE_URL)" SYSTEM_TEST_STAFF_EMAIL="$$email" \
	SYSTEM_TEST_STAFF_PASSWORD="$$password" python -m pytest -m system tests/system -v

# NFR-PRF-01 load measurement, on demand (TD-009 of add-passenger-consultation). Needs `make compose-up`
# on an empty core database: seeds the nominal volume into the local compose project (never a deployed
# environment), then measures the eight consultation reads. Reset with `docker compose down -v`.
test-performance:
	python -m testsupport.consultation_volume --start "$$(date +%F)" \
	  | docker compose --env-file .env exec -T core-db psql -U core -d core_db -q -v ON_ERROR_STOP=1
	python tests/performance/consultation_load.py --base-url http://localhost:8000

lint:
	python -m ruff check $(PYTHON_SOURCES)
	cd web && npm install && npm run build

validate:
	python -m pytest -m "not integration"
	python -m ruff check $(PYTHON_SOURCES)
	docker compose --env-file .env.example config

# Core refuses to start with the placeholder signing key of .env.example (TD-009): run
# `make dev-keys` once to create .env with a local key pair.
compose-up:
	docker compose --env-file .env up --build -d

compose-down:
	docker compose --env-file .env down

# Writes a local RS256 key pair into the git-ignored .env (created from .env.example if missing).
dev-keys:
	python infra/dev_keys.py .env

# Demo data through the public APIs (seed-demo-data). Credentials come only from the git-ignored file
# DEMO_ENV_FILE, never from arguments (TD-009). Dry run first: `make demo-seed ARGS=--dry-run`.
# python3, not python: the production VM, like most servers, has no bare `python`.
DEMO_ENV_FILE ?= .env
DEMO_PYTHON ?= python3
demo-seed:
	set -a; . "$(abspath $(DEMO_ENV_FILE))"; set +a; $(DEMO_PYTHON) -m infra.demo.seed $(ARGS)
