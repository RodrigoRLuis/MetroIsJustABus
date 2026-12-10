# ADR-013: Core's Background Worker

- Status: Proposed
- Date: 2026-12-09
- Number: proposed on #127 as ADR-010; renumbered on 2026-12-09, when #126 gave 010 to staff ticket
  consultation and #129 gave 011 to notification's matching on `main`, and #131 proposes 012
- Change: `add-event-publishing` (TD-001)
- Builds on: `add-event-delivery-retries` (#122), whose TD-001 put outbox publishing in its own process

## Context

Core writes every event to `outbox_events` in the transaction of the state change (invariant 6, NFR-REL-02).
Since #122 the `core-dispatcher` Compose service publishes those rows: one process that runs one loop and does
one job. When publishing still fails after its retries (1, 2, 4 and 8 s), it exits with status 1 and Compose
restarts it.

Core now needs more periodic work than publishing:

- the outbox purge, which deletes published events after 7 days (NFR-DAT-01, `add-event-publishing` TD-004);
- the anonymisation of audit entries, in FEAT-CORE-08 (#55);
- the rolling generation of trips, in #100 (`add-schedules-and-trips` TD-010): the `trip-window` task, which keeps
  each line's trips generated 7 days ahead ([ADR-017](017-rolling-trip-window.md)).

Each job runs for milliseconds to seconds, at intervals from one second to one day. NFR-AVL-02 requires that the
failure of one function does not stop unrelated ones, and NFR-AVL-04 requires that a component recovers from a
failure without manual intervention. NFR-OBS-04 requires that the health of each process is visible.

If these jobs shared the dispatcher's process as it is, a broker outage would stop the purge, and later
anonymisation, for as long as the outage lasts.

## Decision

1. **One background process for core, `core-worker`.** `python -m core.worker` replaces
   `python -m core.dispatcher`, and the `core-worker` Compose service replaces `core-dispatcher`. It uses the same
   image, the same `CORE_DATABASE_URL` and `RABBITMQ_URL`, the same dependencies and the same healthcheck timing.
2. **A list of periodic tasks.** Each task has a name, an interval and a `run_once(now)` that reports whether
   more work is waiting. The first two are `outbox-relay` (every 1 s) and `outbox-purge` (every hour).
3. **A failure stays inside its task.** The scheduler runs every due task in list order, each inside its own
   `try/except Exception`. A failing task is retried after 1, 2, 4 and 8 s, then every 8 s, and never delays
   or stops another task. The worker logs each failure with the task's name and the error's class, never the
   error's message, because the message can quote data. An outage error that the task expects (the database or
   the broker unavailable, a publish the broker refused) logs at `WARNING` below 5 consecutive failures and at
   `ERROR` from the 5th, because a short outage heals by itself. Any other exception is a bug and logs at `ERROR`
   at once.
4. **The worker no longer exits when a task keeps failing.** It turns unhealthy instead. It touches its
   heartbeat file only while no task has failed 5 consecutive runs, so the container healthcheck fails within
   15 s of the 5th failure and passes again after the next successful run. 5 is the attempt count of #122, so
   a stuck relay turns unhealthy after the same 1 + 2 + 4 + 8 s as before.
5. **One thread, bounded runs.** Each run of a task is bounded by its own limits: 150 ms per database statement,
   2 s per broker connection attempt, 30 s of blocked publishing, and at most 100 events per relay run. A slow
   task therefore delays the others by at most one run.
6. **Plain code, no scheduler library.** The scheduler is a short loop in `core/worker.py`, driven by an
   injected clock in tests.

## Consequences

- **The service is renamed.** A `docker compose up -d` without `--remove-orphans` would leave the old
  `core-dispatcher` container running next to `core-worker`. The production deployment and its rollback in
  `.github/workflows/ci-cd.yml` therefore add `--remove-orphans`. An orphan that is left over by mistake is
  safe, because both relays claim rows with `FOR UPDATE SKIP LOCKED`, but it is wasteful and confusing.
- **No exit on failure.** Visibility moves from container restarts to the healthcheck, the `ERROR` log line that
  names the task (and, for the relay, the event), and the relay's lag warning after 60 s. Compose does not
  restart an unhealthy container, and none needs it: the relay reconnects on its next run.
- **A long outage logs one line every 8 s,** about 450 an hour. Accepted: it is an outage, and the lines are short.
- **New jobs plug in as tasks.** FEAT-CORE-08's anonymisation and #100's rolling trip generation each add one task
  to the list in `core/worker.py`, with its own interval. They need no new service, healthcheck or deployment
  entry, and the existing failure isolation, backoff and health rules apply to them unchanged.
- **One task can still hold back the others for one run.** A run that reaches its timeouts delays the next task
  by that long, and no more. A job that needs minutes per run would need its own thread or process; none of the
  planned ones does.
- **Core's API stays independent.** The worker shares the database with the API and nothing else. Core's
  `GET /health` does not depend on the worker or on the broker.

## Alternatives

- **Keep `core-dispatcher` and add the purge to its loop.** Rejected. The dispatcher exits when publishing fails,
  which would stop the purge, and later anonymisation, for as long as the broker is down. The name would also be
  wrong for a process that purges and anonymises.
- **A thread in the Flask process.** Rejected, as #122's TD-001 already did. It would run once per server worker,
  and a broker problem would then affect the API's health (invariant 7, NFR-AVL-02).
- **One container per task.** Rejected. Each needs its own service, healthcheck and deployment entry, for jobs
  that run for milliseconds once an hour.
- **A scheduling library (APScheduler) or cron inside the container.** Rejected. It adds a dependency or a second
  process manager for two fixed intervals, which a short loop with injected time handles and tests without
  sleeping.
- **Exit and let Compose restart the process, as now.** Rejected. One task's failure would restart all of them.
  The unhealthy state replaces the exit as the visible signal.
