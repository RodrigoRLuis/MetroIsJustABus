# Review: add-core-event-consumer

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-07): macOS, Python 3.11.15 in the venv used for the earlier notification changes
(core, notification and ticketing requirements, `pytest-cov` and `typeguard`, as the CI backend job installs).
Docker 29.8.2 with Compose 5.5.0 (OrbStack). Integration tests ran against `postgres:17-alpine` on
`127.0.0.1:55432` and `rabbitmq:4-alpine` on `127.0.0.1:55672`, the containers and ports of
`make test-integration`. Under OrbStack RabbitMQ needs its Erlang cookie passed with
`RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS` and `RABBITMQ_CTL_ERL_ARGS`, so the containers were started by hand and the
Makefile's pytest command was run with `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL`. The planning artifacts were
approved by the notification owner (JSimoes04) before apply. The branch starts from
`feat/add-notification-history` at `a6ba56c`.

Baseline before any code change: CI's command on `a6ba56c`, `CI=true python -m pytest --cov=shared --cov=core
--cov=ticketing --cov=notification`: 477 passed (119 integration), exit 0 (recorded in
`add-notification-history/review.md`).

## Evidence

### 1.1 Statement timeout per caller

- Claim: `platform_common.db.connect` takes an optional `statement_timeout_ms`. Without it the timeout is still
  150 ms, so existing callers are unchanged. A caller can raise it: a 300 ms query fails with the default and
  succeeds with 2000 ms.
- Command: `python -m pytest -q tests/test_platform_db.py tests/integration/test_platform_db.py` (5 passed,
  including the new `test_nfr_com_05_statement_timeout_can_be_raised_per_caller`), then
  `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`.
- Independent check (mutation): with `connect` ignoring the argument and always using 150 ms, the new test
  failed (1 failed, 2 passed); restored, 3 passed.
- Exit code: 0, 0 (ruff first reported one E501 in the new test comment, fixed before the commit)
- Verdict: PASS
