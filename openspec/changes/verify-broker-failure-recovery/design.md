# Design

## Context

See proposal.md - Why. Current state, as found on `main` on 2026-12-10, after PR #177 (`secure-broker-access`) and
PR #184 (`seed-demo-data`) were merged:

- What is already tested, and how:

  | Behaviour | Existing test | Level |
  |---|---|---|
  | Relay retries and holds back on broker failure | `core/tests/test_relay.py`, `core/tests/integration/test_outbox_relay.py` | fake broker / throwaway broker, relay in the test process |
  | Core API works while the broker or worker is down | `test_nfr_avl_02_staff_change_accepted_while_broker_down`, `..._while_worker_stopped` | throwaway database, no broker |
  | Notification worker reconnects after a lost connection | `notification/tests/test_worker.py` (`test_nfr_avl_04_*`) | fake broker |
  | A persistent event survives a broker restart | `test_nfr_rel_02_persistent_event_survives_broker_restart` | opt-in, dedicated Compose broker on 5673; never run in CI |
  | Event reaches notification through the relay | `tests/integration/test_core_to_notification_events.py` | throwaway broker, components in the test process |
  | Follower notified of a disruption | Playwright journey `test_nfr_tst_03_fr_sub_01_follower_is_notified_of_a_disruption` | deployed stack, happy path |

  None of them stops a real container of the deployed stack.
- The development deployment job (`container-build-and-deploy-check`) deploys the full Compose stack on the runner
  with `docker compose --env-file .env.example`, plus a generated key pair and (from #177) generated broker passwords
  in the job environment. The web container's proxy publishes port 8080 and routes `/api/core`, `/api/ticketing` and
  `/api/notification` to the backends. It creates a staff account with `core.accounts.bootstrap_staff`
  (`E2E_STAFF_EMAIL`, `E2E_STAFF_PASSWORD`), runs the Playwright journeys, the HTTP probes (whose graceful-degradation
  probe stops `notification` and, since #177, starts it again), the account smoke check and (from #177)
  `check-broker-access.sh`, then `down -v`.
- `infra/demo/client.py` (from #184) is a standard-library JSON client for the backends behind the proxy:
  `ApiClient(base_url, correlation_id)` with `get`, `post` and `put` taking `body`, `token` and `idempotency_key`,
  raising `ApiError` with the HTTP status and error `code` on failure, and `sign_in(client, email, password)`. It
  returns only the response body on success, not the status code. It is shared by the demo scripts (#148, #149).
- Every service has `restart: unless-stopped` and a healthcheck: the APIs on `/health` (which does not check the
  broker), `core-worker` and `notification-worker` with `--healthcheck`, the broker with `check_running` plus its
  user check. Ticketing's trip consumer is a thread of the `ticketing` container. The broker is on the internal
  `broker` network (from #177) and is reached by tests only through `docker compose exec`.
- Observable effects of events through the public APIs:
  - A passenger who follows a line (`POST /api/v1/subscriptions` on notification) gets an in-app notification
    (`GET /api/v1/notifications`) when staff registers a disruption on it (`POST /api/v1/admin/disruptions`, `201`).
  - Staff capacity override (`PUT /api/v1/admin/trips/{trip_id}/capacity`) writes `core.trip.updated`, and only for a
    trip whose `expected_at` is after now. Ticketing reports the capacity in `GET /api/v1/trips/{trip_id}/occupancy`.
    For a trip it does not hold, ticketing backfills from core, so the trip must be held before the change for the
    result to prove delivery.
  - Validation (`POST /api/v1/validations`, `200` with `decision`) accepts only on a scheduled trip whose boarding
    window contains now (`starts_at <= now < ends_at`).

## Goals / Non-Goals

**Goals:**

- Prove on real containers, in CI, the four recovery paths of the spec: broker restart, notification consumer down,
  ticketing down, broker down at publish time.
- Prove that consultation, sign-in, purchase and validation work while the broker is stopped.
- Keep the tests safe: they stop containers, so they must never run against a stack that is not disposable.

**Non-Goals:**

- Poison messages, retries and dead-lettering of a failing event (covered by `add-event-delivery-retries` tests).
- Database failures, core down during ticketing backfill (covered at integration level).
- Failure tests in production, or on the VM.
- Load or timing measurements.

## Decisions

### TD-001: System tests in pytest against the deployed Compose stack

Serves NFR-TST-06, NFR-TST-02.

Add `tests/system/test_broker_failure_recovery.py`, marked `system`. It talks to the stack only through the public
HTTP APIs of core, ticketing and notification, behind the web proxy as a client would, and controls containers
through the Compose CLI (`stop`, `start`, `restart`, `up -d --wait`, `exec rabbitmq rabbitmqctl`). HTTP calls reuse
`infra/demo/client.py` (`ApiClient`, `ApiError`, `sign_in`) instead of a second client (DRY). Helpers go in
`testsupport/system.py`: the guard of TD-002, the Compose wrapper, the seeding of TD-004 and the waiting of TD-003.
No new dependency.

The specs name success codes (`201`, `200`), and `ApiClient` returned only the body. Decided with the team on
2026-12-10: `ApiClient.request` gains a keyword `with_status=False`; with `True` it returns `(status, body)`. The
default keeps every existing caller and the demo scripts' tests unchanged. Refusals (`401`) come from
`ApiError.status` as before.

Alternatives for the status codes: asserting only the success bodies and dropping the codes from the specs was
rejected, because `201` against `200` is part of each endpoint's contract and a body check would not see a change
between them.

Alternatives:

- **Playwright, next to the end-to-end journeys:** rejected. The checks are API-level (occupancy capacity, notification
  counts, `401`), and the container control and broker inspection are shell work; TypeScript would duplicate the
  backend's HTTP helpers and the existing restart test's Compose handling.
- **Extend the integration tests (throwaway broker, components in the test process):** rejected. Stopping "the
  consumer" there is simulated; it would not exercise the real restart policy, healthchecks, reconnection with the
  client's own broker user (#177) or the relay in `core-worker`.
- **Testcontainers:** rejected. A new dependency to start what Compose already starts.

### TD-002: Opt-in, with a guard against non-disposable stacks

Serves NFR-TST-06, NFR-DEP-02.

The tests run only when `SYSTEM_TEST_COMPOSE` holds the Compose command of the stack (for example
`docker compose --env-file .env.example`), and are skipped otherwise, so `make test` and the backend job skip them
(spec: No stack configured). They also require `SYSTEM_TEST_DISPOSABLE_STACK=yes`, and a base URL
(`SYSTEM_TEST_BASE_URL`, default `http://127.0.0.1:8080`, the web proxy) on `localhost` or `127.0.0.1`; otherwise
they fail before touching any container. `deploy-production` never sets these
variables, and a workflow test asserts so.

Alternatives: a guard on the Compose project name was rejected, because the CI stack and the VM both use the
checkout directory's name; skipping silently on a bad guard was rejected, because a misconfigured run would then
look green.

### TD-003: Wait for outcomes with deadlines, never fixed sleeps

Serves NFR-TST-06.

Real containers cannot take an injected clock, so the project rule "no sleeping or real clocks" is met by polling
for the expected outcome with a deadline instead of sleeping for a guessed time. `wait_until(check, deadline)`
retries a check every second until it passes or the deadline expires, and the failure message carries the last
observed value. Deadlines: 60 s for an event's effect after recovery (NFR-PRF-03's notification target) and 180 s for
a container to become healthy (the deploy job's readiness timeout). Containers are brought back with
`up -d --no-deps --wait <service>`, so recovery starts from a healthy service; `--no-deps` leaves the one-off
migrations and the broker's definitions loader alone, since no test stops them. `--wait` fails at once when a
container is unhealthy for a moment: task 2.2 found that while the broker is down `notification-worker` exits and is
restarted in a loop and `core-worker` turns unhealthy, and both recover by themselves about 30 s after the broker
returns. The command is therefore repeated, a second apart, until it succeeds within the 180 s deadline, and a
failure reports Compose's last output. Decided with the team on 2026-12-10.

Alternatives: fixed sleeps were rejected (slow when generous, flaky when not). For bringing containers back, `up -d`
without `--wait` followed by polling `docker compose ps` was considered and not chosen; repeating `--wait` keeps
Compose's own health handling.

### TD-004: Each test seeds its own data through the public APIs

Serves NFR-TST-02.

Each test creates, with run-unique names: three stops, a line through them (travel 0, 10 and 20 minutes), and a
schedule for every day of the week, published from today for a week. Core generates no trip whose first stop is at or
before now (`publishSchedule`), and a departure is a local time from 00:00 to 23:59 (seed-demo-data TD-004), so a trip
already running cannot be seeded; task 1.2 confirmed both on a stack. The schedule therefore has two departures,
computed as instants in Europe/Lisbon from the time of seeding:

- the **next departure**, at the first whole minute at least 2 minutes after now, so it is still in the future when
  the publication generates trips;
- a **later departure**, 60 minutes after it, for the capacity override, which accepts only a trip that has not
  started.

Each is written as its local `HH:MM`, and the test finds its trip by the line and the first stop's `scheduled_at`.
Near midnight an instant falls on the next service day, which the schedule covers, and its trip runs past midnight
through travel time, as in the demo data (NFR-DAT-03). The test that needs a running trip (purchase and validation
with the broker stopped) waits with TD-003's `wait_until` until the next departure has started, at most about
3 minutes, and then validates on it. Ticketing projects a boarding into occupancy a moment after the validation (task
1.2 read 0 at once and 1 shortly after), so that test also waits for the count with a 60 s deadline. Staff calls use
the account of `SYSTEM_TEST_STAFF_EMAIL` and `SYSTEM_TEST_STAFF_PASSWORD` (in CI, the end-to-end staff account); each
test registers its own passenger.

Decided with the team on 2026-12-10, following the project's documentation, after task 1.2 disproved the first
version of this decision (a departure a few minutes before now, or past 24:00 on the previous service day).

Alternatives:

- **A departure before now, or a `24:xx` departure on the previous service day:** rejected. Core generates neither
  (task 1.2; `publishSchedule` and `DepartureTime` in `contracts/openapi/core-v1.yaml`).
- **Inserting a running trip into the databases:** rejected. It bypasses the APIs and each component's ownership of
  its data, as seed-demo-data and add-web-end-to-end-tests already rejected for their seeds.
- **Validating only on a future trip and expecting a rejection:** rejected. The spec asks for an accepted validation
  counted in occupancy.
- **Sharing the Playwright journeys' seeded network:** rejected, because the two suites run in different steps and
  languages, and a failure test would then depend on another suite's data.

### TD-005: Observe delivery through each consumer's public result

Serves NFR-REL-02, NFR-AVL-04.

A notification is counted by `GET /api/v1/notifications` for the passenger, filtered by the disruption: exactly one
must arrive (no duplicate after a restart). Ticketing's delivery is the capacity reported by occupancy, after the test
first read capacity 50 so the trip is held and no backfill can explain the new value. For the broker restart
scenario only, the test checks with `docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages` that
the event is in `notification.core-events.v1` before restarting the broker, so the test proves the queue survived the
restart and not that the relay published late. `rabbitmqctl` inside the container needs no broker password.

Alternatives: reading queues through the management API was rejected, because the broker is on the internal network
and the test would need the administrator password.

### TD-006: Every test restores the stack

Serves NFR-TST-06.

Each test brings every service it stopped back with TD-003's repeated `up -d --no-deps --wait`, in a fixture's teardown that runs even when the test fails, (and a session fixture checks
all services are healthy at the start and at the end), so one failing test does not cascade into the next or into the
deployment's later steps. Tests run in file order; they do not run in parallel.

### TD-007: Run in the development deployment job

Serves NFR-TST-06, NFR-TST-02, NFR-AVL-02.

A step `Run broker failure and recovery tests` in `container-build-and-deploy-check`, after `Check broker isolation
and permissions` (#177) and before teardown, sets up Python, installs `pytest`, and runs
`python -m pytest -m system tests/system -v` with the variables of TD-002 and the end-to-end staff account. The
existing `Show service logs on failure` step also shows `rabbitmq`, `core-worker`, `ticketing` and
`notification-worker`. The run takes a few minutes, mostly waiting for the broker to restart (about 30 s).

Alternatives:

- **A separate job with its own stack:** rejected. It would build and start everything again (about 10 minutes more).
- **Run before the Playwright journeys:** rejected. The journeys and probes check the healthy stack first; failures in
  recovery should not hide them.

### TD-008: Local run

Serves NFR-TST-02.

`make test-system` runs the same tests against a disposable local stack started with
`docker compose --env-file .env -p metro-system up -d --wait`, creating its own staff account with
`bootstrap_staff`, and taking it down with `down -v` afterwards. `docs/broker-topology.md` documents it, including
that the ports the stack publishes (8080 for the proxy, 8000 to 8002, 3000) must be free. `SYSTEM_COMPOSE` and
`SYSTEM_BASE_URL` can be overridden, like the other test targets' variables.

`up` gets up to three attempts. Task 5.2 found, on a fresh stack on a slower machine, that the broker's healthcheck
(`rabbitmqctl`, run as root) can create `/var/lib/rabbitmq/.erlang.cookie` before the broker does; the broker then
cannot read it (`eacces`) and is unhealthy until its restart policy brings it back. A fresh broker alone started
cleanly three times out of three. Decided with the team on 2026-12-11: retry in the target here, and fix the
healthcheck itself outside this change, since it touches the broker of every environment. A single retry was not
enough: the second `up` then failed on `core-worker`, unhealthy until it reconnects to the returned broker (as in
TD-003), so the target allows three attempts.

Revised on 2026-12-11, with the team, after running the target through `make` itself (task 5.4): the retries do not
cover the cookie problem. Two runs failed all three attempts on the broker, which crashed with `eacces` once and
stayed unhealthy, because the cookie the healthcheck had created stays in the volume. The healthcheck is therefore
fixed in this change, in `docker-compose.yml`, for every environment: it runs its commands only once
`/var/lib/rabbitmq/.erlang.cookie` exists, so the broker always creates its own cookie first, and it has a
`start_period` of 60 s, so a slow first boot is not counted as failures. The three attempts stay, for the workers
that are unhealthy until they reconnect. Alternatives considered: running the checks as the `rabbitmq` user (needs a
privilege-dropping tool in the image's healthcheck, which the image does not promise), and setting the cookie through
the environment (`RABBITMQ_ERLANG_COOKIE` is deprecated, and it adds a secret to manage).

## Risks / Trade-offs

- **Longer CI runs:** a few minutes on every run → acceptable for the requirement; the tests share the stack already
  deployed.
- **Timing on slow runners:** the deadlines are generous (60 s and 180 s) and every wait polls for an outcome, so a
  slow runner makes the test slower, not red.
- **Destructive tests:** mitigated by TD-002's guard and by `deploy-production` never setting the variables.
- **Waiting for a running trip:** core cannot seed a trip that has already started (task 1.2), so the purchase and
  validation test waits up to about 3 minutes for its next departure → one wait per run, polled, with the broker
  stopped meanwhile; acceptable for the requirement.
- **Builds on #177:** the CI step goes after #177's broker check and uses its generated passwords; #177 is on `main`.
- **Shared client:** `infra/demo/client.py` is also used by the demo scripts; this change only imports it. Any change
  it needs is additive and keeps the demo scripts' behaviour and tests unchanged.

## Migration Plan

None: tests and CI only. Rollback is reverting the PR.

## Open Questions

None.
