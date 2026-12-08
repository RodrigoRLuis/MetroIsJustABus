# Review: migrate-declarative-broker-topology

- Claim: Declarative RabbitMQ definitions match `contracts/events/` `x-consumers`, Compose mounts `rabbitmq.conf` and `definitions.json` without `RABBITMQ_MANAGEMENT_URL` on Core, CI loads `definitions.json`, and `EventPublisher.publish` uses `mandatory=True` and publisher confirms.
- Command: `python -m pytest --noconftest tests/test_event_routing.py tests/test_broker_topology.py core/tests/test_messaging.py`
- Exit code: 0 (6 passed in 5.86s)
- Verdict: PASS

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
