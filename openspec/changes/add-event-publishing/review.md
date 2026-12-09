# Review: add-event-publishing

Evidence for each task, recorded during `/opsx:apply` on branch `feat/add-event-publishing` (2026-12-09),
with the project's `.venv`. Exit codes are as observed. `make test-integration` ran with its container names and
ports overridden (`TEST_PG_CONTAINER=events-test-pg TEST_MQ_CONTAINER=events-test-mq TEST_PG_PORT=56432
TEST_MQ_PORT=56672 TEST_MQ_MANAGEMENT_PORT=56673`), because another worktree's test containers held the defaults;
the recipe is otherwise unchanged.

## Task evidence

| Task | Claim | Command | Exit code | Verdict |
|------|-------|---------|-----------|---------|
| 1.1 | `origin/main` (`71260e1`) is merged. Git's virtual merge base left 19 files in conflict (add/add on the schedules files, because `main` holds #98 as a squash while this branch forked from `feat/add-schedules-and-trips` at `5e9c416`). Each was re-merged with `git merge-file` on base `5e9c416`, ours `HEAD`, theirs `origin/main`: all 19 merged without a conflict. Every path `main` changed since `5e9c416` was then compared with that same 3-way merge: all equal, except the active `openspec/changes/add-schedules-and-trips/`, which git had kept although this branch never changed it and `main` archived it (`8e2af3b`); it is removed. One semantic clash remained: `main`'s a909d6f added `lock_trips(line_id, first, last)` to `ScheduleRepository` and `PlannerStore`, and this branch's disruption work had added `lock_trips(trip_ids)` to the same classes, so the later definition hid the earlier (35 failed, 46 errors). The id-based one is renamed `lock_trips_by_id` (repository, planner protocol, `TripPlanner.rebuild`, the unit-test fake); an AST scan finds no other duplicate definition. `core/dispatcher.py`, `shared/platform_common/heartbeat.py`, `009_outbox_dispatch` and `010_disruption_registration` exist. The one skip is `main`'s `test_event_routing.py` case that needs `RABBITMQ_TEST_COMPOSE_PROJECT` | `make test` (872 passed); `make test-integration` (487 passed, 1 skipped); `openspec validate add-event-publishing --strict` ("valid"); `ruff check` (all passed) | 0 | PASS |
| 2.1 | `docs/adr/010-core-background-worker.md` (Proposed) records TD-001: context (#122's one-job dispatcher, the purge, FEAT-CORE-08's anonymisation and #100's rolling generation), the six-point decision, the five rejected alternatives with their reasons, and the consequences (rename and `--remove-orphans`, no exit and the unhealthy state instead, where #55 and #100 plug in as tasks). TD-001 links it. `docs/adr/` has no other 010 | `ls docs/adr \| grep -c '^010'` (prints `1`); `ls` of the link target relative to `design.md` | 0 | PASS |
