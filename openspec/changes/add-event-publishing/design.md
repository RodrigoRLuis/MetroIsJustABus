# Design

## Context

See proposal.md - Why. Current state, as found on `origin/main` (2026-12-09), which task 1.1 merges into this branch:

- `core/dispatcher.py` (`add-event-delivery-retries`, #122) runs as the `core-dispatcher` Compose service. In each
  transaction, `Outbox.claim_next()` locks the oldest pending row (`ORDER BY occurred_at, event_id LIMIT 1 FOR UPDATE
  SKIP LOCKED`). The dispatcher then publishes the row through `EventPublisher`, calls `mark_published()` and
  commits. A failure rolls back and is retried through `platform_common.runtime.retry` after 1, 2, 4 and 8 s. After
  that the process exits 1 and Compose restarts it. A failing row therefore blocks every row behind it
  (#122 TD-002, TD-003). The dispatcher touches `/tmp/core-dispatcher-alive` after each poll, and
  `--healthcheck` reads it through `platform_common.heartbeat`, which goes stale after 15 s.
- `core/messaging.py` publishes persistent, mandatory and confirmed messages with `message_id = event_id` and the
  `correlation_id`, without declaring topology (#114). The message carries no `type`.
- Migration `009_outbox_dispatch` adds the partial index `outbox_events (occurred_at, event_id) WHERE published_at IS
  NULL`. Nothing deletes outbox rows. `core_app` already has `DELETE` on `outbox_events` (migration 002).
- This branch adds `010_disruption_registration`, so the next free number is 011. `main` has two migrations
  numbered 009. yoyo identifies a migration by its file name, so both apply.
- `core.database.connect` sets a 2 s connect timeout and a 150 ms statement timeout.
- Production runs `docker compose --env-file .env up --build -d`, and its rollback runs `up -d` again, both without
  `--remove-orphans` (`.github/workflows/ci-cd.yml`).
- Core's tables: `outbox_events`, `accounts`, `stops`, `lines`, `line_stops`, `schedules`, `schedule_stops`,
  `schedule_trips`, `schedule_trip_stop_times`, `trips`, `trip_stop_times`, `disruptions`, `disruption_lines`,
  `disruption_stops`, `disruption_trips`. No `audit_entries` table exists yet (FEAT-CORE-08).

## Goals / Non-Goals

**Goals:**

- One background process for all of core's periodic work, in which a task's failure stays local to that task.
- Keep #122's publishing rules (order, claim, confirm, mark), and move them into a task without changing them.
- Give the outbox a lifecycle, and write down core's retention policy for every table it owns.
- Close the delivery claims of the three earlier changes with acceptance tests against real containers.

**Non-Goals:**

- Letting a later event overtake a failing one (TD-002).
- Metrics, dashboards or alerting (NFR-OBS-02, NFR-OBS-05): the production observability stack is an open decision.
  The lag warning is a log line.
- Topology, consumer behaviour, event contracts.

## Decisions

### TD-001: One background process, `core-worker`, running a list of periodic tasks

**Requirements:** NFR-AVL-02, NFR-AVL-04, NFR-OBS-04. ADR: [`docs/adr/010-core-background-worker.md`](../../../docs/adr/010-core-background-worker.md).

`python -m core.worker` replaces `python -m core.dispatcher`, and the `core-worker` Compose service replaces
`core-dispatcher`. It uses the same image, environment, dependencies and healthcheck timing. The worker holds a list
of tasks. Each task has a name, an interval and a `run_once(now)` that reports whether more work is waiting:

| Task | Interval | More work waiting |
|---|---|---|
| `outbox-relay` | 1 s | it published a full run of 100 events |
| `outbox-purge` | 1 h | never: one run deletes everything expired |

The scheduler's `run_once(now)` runs every due task in list order, each inside its own `try/except Exception`:

- **Success:** it resets the task's failure count. The task is due again at once when more work is waiting, else
  after its interval.
- **Failure:** it increments the count and makes the task due again after `BACKOFF_SECONDS[min(failures, 4) - 1]`,
  that is 1, 2, 4, 8, 8, … s. It logs one line with the task name and the error class, never the error message,
  because the message can quote data. The level depends on the kind of error. Each task names the outage errors it
  expects (the database or the broker unavailable, a publish the broker refused): those log `WARNING` below 5
  consecutive failures and `ERROR` from the 5th, because a short outage heals by itself. Any other exception is a
  bug and logs `ERROR` at once, as the spec's "Unexpected error in one task" scenario requires. The team chose this
  split on 2026-12-09, during apply, when the scenario and the first wording of this rule disagreed.
  `KeyboardInterrupt` and `SystemExit` are not caught.
- **Health:** after each pass, it touches the heartbeat file (`/tmp/core-worker-alive`) only if no task has 5 or
  more consecutive failures. With the existing 15 s staleness, the healthcheck fails within 15 s of the 5th failure,
  and passes again after the next successful run. 5 is #122's `ATTEMPTS`, so a stuck relay turns unhealthy after
  the same 1 + 2 + 4 + 8 s as before.

The loop calls `run_once(clock())`, then waits until the earliest due time, at most 1 s. While the relay holds an
open broker connection, it waits through `connection.sleep`, as the dispatcher does, so that AMQP heartbeats are
answered. Tests drive `run_once` with an injected clock and never sleep. SIGTERM sets a stop flag: the current task
finishes and the loop ends. A missing `CORE_DATABASE_URL` or `RABBITMQ_URL` still exits 1 at start, and the log names
the variable, never its value.

All tasks run on one thread. A task's run is bounded by its own timeouts: 150 ms per statement, 2 s per broker
connect, 30 s blocked publish, and 100 events per relay run. So a slow task delays the others by at most one run.
It never stops them.

Alternatives considered:

- **Keep `core-dispatcher` and add the purge to its loop.** Rejected. The dispatcher exits when publishing fails,
  which would stop the purge, and later audit anonymisation, for as long as the broker is down. The name would also
  be wrong for a process that purges and anonymises.
- **A thread in the Flask process.** Rejected, as #122 TD-001 already did. It runs once per server worker. A broker
  problem then couples to the API's health (invariant 7, NFR-AVL-02).
- **One container per task.** Rejected. Each needs its own service, healthcheck and deployment entry, for jobs that
  run for milliseconds once an hour.
- **A scheduling library (APScheduler) or cron in the container.** Rejected. It adds a dependency or a second
  process manager, for two fixed intervals that a 40-line loop handles with injected time.
- **Exit and let Compose restart, as now.** Rejected, because one task's failure would restart all of them. The
  unhealthy state replaces the exit as the visible signal. Compose does not restart unhealthy containers, and none
  needs it: the relay reconnects on its next run.

### TD-002: The relay task keeps #122's ordering and claim; at most 100 events per run

**Requirements:** NFR-REL-02, NFR-COM-05, NFR-COM-06, FR-NET-06, FR-DIS-06.

`core/relay.py` holds the dispatcher's `publish_next()` unchanged:

- one row per transaction, through `claim_next()`;
- publish with confirm, then `mark_published(clock())`, then commit;
- on `AMQPError`, roll back, disconnect, and raise.

A run calls it until it returns `False`, or 100 events are published, or a publish fails. A failure ends the run
and the scheduler's backoff applies (TD-001). The relay never sleeps inside a run.

The 100 cap only bounds how long the other tasks wait during a backlog. For example, one open-ended cancellation
writes 4,520 events, and the purge must still get a turn among them.

The retries keep the delays of #122 (1, 2, 4, 8 s) and continue every 8 s instead of exiting. Each attempt stays
bounded by its own timeouts. The old exit-and-restart cycle also retried forever, only less visibly.

On its first start, the relay publishes every pending row, the oldest first, however old (NFR-REL-02). #122's
optional step for marking a historic backlog as published stays documented in `docs/broker-topology.md`.

Alternatives considered:

- **Per-event backoff (`attempts`, `last_error`, `next_attempt_at`), letting later events overtake a failing one.**
  This was explore decision 3. The team rejected it on 2026-12-09 and kept #122's rule:
  - Overtaking reorders the changes to one trip or disruption. Notification would then record the older change as
    stale and drop it.
  - An unroutable or nacked event is a configuration fault to fix, not to route around.
  - It adds three columns and a second ordering rule to test.
  - Visibility comes from the unhealthy worker, the `ERROR` log naming the event, and the lag warning (TD-005).
- **Up to 100 rows claimed and marked in one transaction.** This was explore decision 2. Rejected for #122's
  reasons:
  - A crash republishes up to 100 events instead of one.
  - 100 row locks would be held through 100 confirm waits.
  - It is not faster, because each `basic_publish` already waits for its own confirm.
- **LISTEN/NOTIFY instead of polling.** Rejected. A 1 s poll is far inside NFR-PRF-03's 60 s. NOTIFY needs its own
  listening connection, and it still needs the poll as a fallback for missed notifications.

### TD-003: The message type property

**Requirements:** FR-NET-06, FR-DIS-06, NFR-OBS-01.

`EventPublisher.publish` adds `type=event["event_type"]` to `pika.BasicProperties`. Consumers keep routing and
validating by the envelope. The property is for the management UI and for tracing. It is not part of the contract,
so `contracts/` does not change.

Explore decision 4 also asked for `message_id = event_id`, `correlation_id`, persistence, and an end to the
`PUBLISHER_MESSAGE_ID` bug. #122 delivered all of them (its TD-004), and #114 closed #111.

### TD-004: Outbox purge: published events older than 7 days, hourly, in batches of 500

**Requirements:** NFR-DAT-01.

`core/outbox_purge.py` runs this:

```
cutoff = clock() - timedelta(days=7)        -- UTC-aware instant: elapsed time, not wall-clock days
repeat:
  BEGIN
    DELETE FROM outbox_events WHERE event_id IN (
      SELECT event_id FROM outbox_events
      WHERE published_at < cutoff ORDER BY published_at LIMIT 500)
  COMMIT
until a batch deletes fewer than 500 rows, or the worker is stopping
```

- **Pending events are never deleted.** The predicate never matches `published_at IS NULL`.
- **No contention with the relay.** The relay locks only pending rows, and `mark_published` sets `published_at` to
  now, which is never older than the cutoff.
- **Each batch commits on its own.** A failure, such as the database going down or a statement timeout, loses no
  progress and deletes nothing that should stay.
- **500 rows per batch.** The batch must fit core's 150 ms statement timeout. Task 3.4 measures it against real
  PostgreSQL.
- **Logging.** The run logs one `INFO` line with the number deleted.

**Why 7 days.** The outbox is a delivery buffer, not history. FR-HIS-01's history lives in the domain tables, and
each consumer keeps its own copy. A published row only answers "did core emit this event, and when". A week covers a
weekend plus the time to notice a delivery incident and inspect the DLQ. After that, any replay would be rebuilt
from the domain tables anyway.

Alternatives considered:

- **Delete on publish.** Rejected. It keeps no trace for diagnosis.
- **30 days.** Rejected. Thirty days of storage would answer the same question as seven.
- **Keep forever** (#122 TD-008). Rejected. Growth is unbounded, at thousands of rows per publication, and
  NFR-DAT-01 asks for a defined end.
- **Partition by day and drop partitions.** Rejected as too much for this volume.
- **One `DELETE` of every expired row.** Rejected. It can exceed the statement timeout after a long outage, and
  then it deletes nothing.

### TD-005: Logging and the 60 s lag warning

**Requirements:** NFR-OBS-01.

The relay keeps #122's one JSON line per published or failed event, with `event_id`, `event_type` and the event's
`correlation_id` in the line's `correlation_id` field. A run's events come from different requests, so no single
`correlation_id` could describe a batch. A per-run summary line would add nothing. Event `data` and URLs are never
logged.

At most once every 60 s, and before it publishes, the relay checks the lag. The query selects the oldest pending
row's `event_id`, `correlation_id` and `occurred_at`, through the 009 index. If that row is more than 60 s older
than `clock()`, the relay logs a `WARNING` with the event's ids and its age in seconds.

The check runs even when the publish then fails, because an outage is when lag matters. Checking only once a minute
both rate-limits the warning and keeps the query cheap.

**Why 60 s.** It is NFR-PRF-03's whole budget. An event still in the outbox after 60 s has already missed the
notification target. At nominal load the lag is about the 1 s poll. A 4,520-event cancellation drains in well under
a minute, so it does not trigger the warning.

Alternatives considered:

- **15 s.** Rejected. It would fire on every large disruption burst.
- **A metrics gauge with an alert rule.** Deferred, because the stack is an open decision.

### TD-006: Migration `011_outbox_retention`

**Requirements:** NFR-DAT-01, NFR-DEP-08.

- **Up:** `CREATE INDEX outbox_events_published ON outbox_events (published_at) WHERE published_at IS NOT NULL;`
- **Rollback:** `DROP INDEX IF EXISTS outbox_events_published;`

The index keeps each purge batch an index range scan, not a full scan of the outbox every hour.

**Compatibility.** The change is additive. The previous release never reads the index, and `mark_published` only
gains one index entry per row. The migration runs inside yoyo's transaction, so the index cannot be built
`CONCURRENTLY`. The build briefly blocks outbox writes during `core-migrate`, which already runs inside the
deployment window.

**Owner:** core.

### TD-007: Deployment: rename the service, remove the orphan

**Requirements:** NFR-OBS-04, NFR-AVL-04.

`docker-compose.yml` renames `core-dispatcher` to `core-worker`. The command becomes
`["python", "-m", "core.worker"]`, and the healthcheck runs `python -m core.worker --healthcheck`, with the same
5 s interval, 3 s timeout and 2 retries. Everything else stays as it was: the image, `CORE_DATABASE_URL` and
`RABBITMQ_URL`, `depends_on` `core-migrate` and `rabbitmq-definitions`, and `restart: unless-stopped`.

`.env.example` needs no new variable. The intervals, the 7 days and the 60 s are constants in code, with the reason
written next to each. `RABBITMQ_MANAGEMENT_URL` is not needed by core since #114, unlike explore decision 4 assumed.

A renamed service leaves the old container running under `up -d`. The production `up` and its rollback therefore
add `--remove-orphans`. Until then, an old `core-dispatcher` would keep publishing next to `core-worker`. That is
safe through `SKIP LOCKED`, but wasteful and confusing.

The development deployment in CI starts from a fresh project and tears it down, so it needs no change. Its health
wait already covers every service that has a healthcheck.

**Alternatives considered:**

- **Keep the service name `core-dispatcher`.** Rejected, because the name would be wrong once the service purges and
  anonymises.
- **Run both services for one release.** Rejected. It brings no benefit and doubles the broker connections.

### TD-008: `docs/data-retention.md`, one table for core

**Requirements:** NFR-DAT-01, FR-HIS-01, FR-ACC-05.

The document has one row per type of data, with these columns:

- data (and its tables);
- what ends its active life;
- how long it is kept after that;
- what happens at the end;
- what enforces it;
- why.

Planned rows, each to be checked against the code in task 4.1:

- **Outbox, pending.** Ended by the broker's confirm. Kept until published, however long. Never deleted. Enforced
  by the purge predicate (TD-004). Why: NFR-REL-02.
- **Outbox, published.** Ended by `published_at`. Kept 7 days. Deleted by the `outbox-purge` task, hourly. Why:
  TD-004.
- **Network: `stops`, `lines`, `line_stops`.** Ended by deactivation, never by deletion. Kept indefinitely, with no
  purge. Why: past trips, tickets and validations refer to them (FR-NET-07, FR-HIS-01).
- **Schedules and trips: `schedules`, `schedule_trips`, `trips`, `trip_stop_times`.** Ended by withdrawal, or once
  the trip has run. Kept indefinitely, with no purge. Why: FR-HIS-01.
  `schedule_stops` and `schedule_trip_stop_times` are unused and will be dropped in a later release
  (`add-schedules-and-trips` review).
- **Disruptions: `disruptions`, `disruption_lines`, `disruption_stops`, `disruption_trips`.** Ended by resolution or
  withdrawal. Kept indefinitely, with no purge, including the registration `Idempotency-Key`. Why: FR-HIS-01.
- **`accounts`.** Ended by the passenger deleting the account. The row is anonymised at once: the personal fields
  are cleared and the id is kept (FR-ACC-05, existing). Enforced by `AccountService` and the
  `accounts_deleted_is_anonymised_check` constraint.
- **Audit entries.** Defined by FEAT-CORE-08.

The document covers core only. Other components document their own data; `docs/ticketing.md` already has a
section. A test checks that every table created by `core/migrations/` appears in the document, so a new table
without a policy fails CI.

Alternative considered: a retention line in each capability spec. Rejected. NFR-DAT-01 is answered best in one
place that a reviewer can read at once. The spec requires the document (requirement "Core data retention policy").

### TD-009: Test strategy

**Requirements:** NFR-TST-02, NFR-TST-04, NFR-TST-06.

**Unit tests** use fakes, an injected clock, a heartbeat path in `tmp_path`, and no sleep.

Scheduler:

- a task's failure does not delay another task (`test_nfr_avl_02_purge_runs_while_publishing_fails`);
- an unexpected exception is caught and logged with the task name
  (`test_nfr_avl_04_task_error_does_not_stop_other_tasks`);
- the backoff is 1, 2, 4, 8 s and then 8 s (`test_nfr_com_05_relay_retries_every_8_s_after_backoff`);
- the worker turns unhealthy at the 5th failure and healthy after a success
  (`test_nfr_obs_04_worker_unhealthy_after_5_failed_runs`, `test_nfr_obs_04_worker_healthy_again_after_success`);
- a missing configuration exits 1 (`test_nfr_avl_04_worker_needs_its_configuration`, renamed).

Relay:

- the #122 unit tests move from `test_dispatcher.py` to `test_relay.py`, with their names where their behaviour is
  unchanged;
- a run publishes at most 100 events (`test_nfr_avl_02_relay_run_publishes_at_most_100`);
- the lag warning fires above 60 s, at most once a minute (`test_nfr_obs_01_lag_warning_after_60_s_once_a_minute`),
  and not under 60 s (`test_nfr_obs_01_no_lag_warning_under_60_s`);
- logs carry no event data (`test_nfr_obs_01_publish_log_has_no_event_data`).

Purge:

- the cutoff counts elapsed time across the change of clocks
  (`test_nfr_dat_03_retention_counts_elapsed_time_across_clock_change`).

Publisher:

- the message carries the event type (`test_fr_net_06_message_type_is_event_type`).

**Integration tests** run against real PostgreSQL and RabbitMQ, with the `integration` marker and without skips in
CI. Waits use `channel.consume(inactivity_timeout=…)` with a deadline, never `sleep`.

- `test_fr_net_06_stop_created_event_reaches_notification_queue`: staff creates a stop through the API, the worker
  runs, and the event is in `notification.core-events.v1` and not in ticketing's queue.
- `test_fr_dis_06_disruption_registered_event_reaches_notification_queue`: through the disruption API.
- `test_nfr_rel_02_backlog_published_at_first_start`: rows days old are published in `occurred_at` order.
- `test_nfr_rel_02_failed_event_holds_back_later_events`: an unroutable first event leaves a later one pending;
  once routable, both are published in order.
- `test_nfr_rel_02_restart_after_confirm_republishes_same_event_id`: the confirm succeeds, the process stops before
  the commit, and both deliveries carry the same `event_id`. The existing end-to-end
  `test_nfr_com_06_republished_outbox_event_applied_once` shows that notification applies it once.
- `test_nfr_com_06_two_workers_publish_each_event_once`: two relays on two threads take 50 rows, and each
  `event_id` is delivered once.
- `test_nfr_avl_02_staff_change_accepted_while_broker_down`: the worker runs against an unreachable broker; staff
  creates a stop and gets `201`, and the event stays pending.
- `test_nfr_dat_01_purge_keeps_pending_and_recent_events`,
  `test_nfr_dat_01_purge_deletes_2500_expired_events_in_batches` (it also measures the batch time against the 150 ms
  timeout) and `test_nfr_dat_01_purge_with_database_down_deletes_nothing`.

**Rewritten #122 tests.** The following assert the exit that TD-001 removes, and are rewritten:

- `test_nfr_com_05_dispatcher_exits_after_last_attempt_with_event_pending` becomes
  `test_nfr_com_05_relay_keeps_retrying_with_event_pending`;
- `test_nfr_com_05_dispatcher_exits_when_broker_stays_unreachable` becomes
  `test_nfr_obs_04_worker_unhealthy_after_5_failed_runs`.

`review.md` records each rewrite.

**Other tests:**

- **Configuration and documents:** `tests/test_deployment_config.py` and `tests/test_broker_topology.py` check
  `core-worker` and `--remove-orphans`. `test_nfr_dat_01_every_core_table_has_retention_policy` checks the
  retention document.
- **End to end:** `tests/integration/test_core_to_notification_events.py` uses the worker's relay instead of
  `Dispatcher`.

### Cross-component interactions

- **Core to RabbitMQ.**
  - Unchanged from #122: an asynchronous AMQP publish with confirms, and the `contracts/events/*.schema.json`
    contract.
  - Per attempt: 2 s to connect, 30 s blocked at most.
  - Retries: 1, 2, 4 and 8 s, then every 8 s.
  - If the broker is down, events wait in the outbox, the API is unaffected, the purge keeps running and the worker
    turns unhealthy.
  - Duplicates: a restart between the confirm and the commit republishes the event with the same `event_id`, and
    consumers deduplicate.
  - Consistency: the transactional outbox (NFR-COM-07).
  - Ordering: strict per process, best effort across a deployment overlap. Consumers tolerate reordering
    (NFR-REL-06, delivered by #122).
- No new path, no synchronous call, no contract change.

## Risks / Trade-offs

- **One bad event stops all publishing (kept on purpose, TD-002).** Mitigations:
  - the worker turns unhealthy about 15 s later;
  - every retry logs the `event_id` (at `ERROR` from the 5th);
  - the lag warning fires after 60 s;
  - recovery is documented in `docs/broker-topology.md`: fix the definitions, rerun `rabbitmq-definitions`, and the
    next retry publishes the event.
- **A long outage logs a line every 8 s (450 an hour).** Accepted: it is an outage, and the lines are short.
- **Index build at deployment.** Briefly blocks outbox writes while `core-migrate` runs, inside the deployment
  window. The outbox is small, because published rows older than 7 days go once 011 is live.
- **An orphan `core-dispatcher` after a manual `up` without `--remove-orphans`.** Safe through `SKIP LOCKED`. The
  deployment notes in `docs/broker-topology.md` say to remove it.
- **A purge batch over 150 ms.** It only delays the purge, and the next run continues. Task 3.4 measures the batch
  size.
- **Deploying before #120.** Notification dead-letters `core.schedule.*` version 2. #120 is a deployment
  prerequisite (Migration Plan step 1).
- **A purged event cannot be inspected after 7 days.** Accepted (TD-004): history stays in the domain tables.

## Migration Plan

1. Prerequisites: #116 (this branch's base) is merged or rebased, #120 is merged, and task 1.1 merged
   `origin/main`.
2. Deploy as usual:
   - `core-migrate` applies `011_outbox_retention`;
   - `docker compose up --build -d --remove-orphans` stops `core-dispatcher` with SIGTERM (it finishes its current
     event) and starts `core-worker`;
   - the first relay run publishes any pending backlog, and the first purge run deletes published rows older than
     7 days.
3. Verify:
   - `core-worker` is healthy;
   - `SELECT count(*) FROM outbox_events WHERE published_at IS NULL` falls to 0;
   - the worker's log shows the purge count;
   - core's `GET /health` is ready.
4. Rollback:
   - the existing rollback step redeploys the previous commit with `--remove-orphans`, which brings back
     `core-dispatcher` and removes `core-worker`;
   - pending rows stay pending, and the dispatcher publishes them;
   - the 011 index can stay, because the previous release ignores it. `011_outbox_retention.rollback.sql` drops it
     if needed;
   - rows already purged were published more than 7 days earlier, so no pending event is lost.
