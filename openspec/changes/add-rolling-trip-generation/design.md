# Design

## Context

See proposal.md (Why) for the motivation. The current state that shapes the approach:

- `TripPlanner` (`core/schedules/planner.py`) already does every step on a day range:
  - `reconcile(line_id, first, last, now, cid)` withdraws, reinstates and generates per day (TD-005 of
    `add-schedules-and-trips`);
  - `_missing` yields the winner's template trips that have no trip on the day in any status, and whose first stop
    is after now;
  - `_insert` applies `core.disruptions.effects.apply` before storing, so a trip is born with its disruption
    effects, and writes one `core.trip.scheduled` per trip.

  Generation is idempotent through `UNIQUE (schedule_trip_id, service_day)`. TD-010 there kept the day range so
  that "a rolling job can call it later".
- `ScheduleService.publish` and `withdraw` lock the line, then the line's trips, then read now (TD-007 there), and
  call `reconcile(line, valid_from, valid_to)`. `recompute_line` touches only stored unstarted trips.
- `core-worker` (ADR-013) runs a list of `Task`s with an injected clock, per-task backoff (1, 2, 4, 8 s) and
  failure isolation. `run_once(now)` returns True when more work is waiting, and the task then runs again at once.
  Existing tasks: `outbox-relay`, `outbox-purge`, `audit-anonymise`.
- `GET /api/v1/trips` pages stored trips by `(updated_at, trip_id)` with an opaque version-1 cursor
  (`encode_keyset` in `core/trips/api.py`). Only web calls the list. Ticketing backfills through
  `GET /api/v1/trips/{trip_id}` (`ticketing/backfill.py`).
- Web's `listTripsInRange` merges pages by `trip_id` (`web/src/api/coreNetwork.ts`). `LinePage` already says
  "live trip information is not available yet" when the timetable has trips and the list has none.

## Goals / Non-Goals

**Goals:**

- Bound the work of one publication, line edit or job run to 7 days of trips.
- Keep exactly one rule for "which trips a day has": the planner. Projected trips use it too.
- No new service, no change to event schemas or to ticketing and notification. The only migration is TD-009's,
  which widens the schedule window check.

**Non-Goals:**

- Generating trips more than 7 days ahead on request, for example for a staff action on day 10.

## Decisions

### TD-001: A window of 7 Lisbon service days, as a constant

Serves: FR-NET-03, NFR-PRF-03, NFR-DAT-03.

The window is `lisbon_date(now)` to `lisbon_date(now) + 6`. It is `TRIP_WINDOW_DAYS = 7` in
`core/schedules/planner.py`, next to the planner that applies it. 7 days gives about 420 trips for a line with 60
runs a day, against 5,400 for 90 days. It also leaves six days of generated trips if the worker stops, so
validation of today's trips does not depend on the worker running every hour.

- Rejected: 1 or 2 days. A worker outage of a day would leave today without trips, and ticketing could not
  validate them.
- Rejected: 30 days. It bounds the work four times less, and projected trips cover the later days anyway.
- Rejected: an environment variable. The value is a product rule, the same in every environment, and tests set
  the clock instead.

### TD-002: The `trip-window` worker task reconciles one line per run

Serves: FR-NET-03, FR-NET-04, NFR-COM-06, NFR-PRF-03.

A new `TripWindow` task in `core/trip_window.py`, registered in `core/worker.py` after `outbox-relay`:

- `interval` is 3,600 s. `expected_errors` are `DependencyUnavailable` and `ConcurrentChange`; a lock wait that
  runs out means a staff write holds the line, and the worker's backoff retries 1 s later.
- A pass starts by reading the ids of active lines with a published schedule covering any day of the window,
  ordered by id. Each `run_once` takes the next line and, in one transaction, does what publication does:
  1. lock the line (`FOR UPDATE`, the 100 ms lock wait of the network repository);
  2. lock the line's trips from today;
  3. read now;
  4. call `reconcile(line, today, today + 6, now, cid)` with a new correlation id;
  5. commit.

  The line leaves the queue only after the commit. `run_once` returns True while lines remain, so the relay runs
  between lines and publishes the new events at once.
- Reconciling the whole window, and not only the day that entered it, is what makes repeats and missed runs safe.
  A repeat finds nothing missing. A missed run is made up by the next one, for every day of the window. A
  schedule published while the task waits for the line lock is reconciled under the same lock order as
  publication (TD-007 of `add-schedules-and-trips`), so the two run one after the other. The cost when nothing
  is missing is one read of 7 days of the line's trips.
- The task logs one line per pass, with the number of lines and of trips generated, and never trip data.

Alternatives:

- Rejected: run once a day just after Lisbon midnight. A failed or missed run would leave the day missing for a
  day. Hourly makes up for it within the hour, at little extra cost.
- Rejected: generate only the day that entered the window. Missed days would need a stored "generated up to"
  marker per line. Reconciling the window needs none.
- Rejected: all lines in one run. With 20 lines it could hold the relay back for seconds, against ADR-013's
  bounded runs.

### TD-003: Trips are stored only within the window; every staff change still updates them at once

Serves: FR-NET-03, FR-NET-04, FR-NET-07, FR-DIS-04, FR-INF-07, NFR-PRF-03.

- **Staff schedule actions reconcile only the window.** `publish` and `withdraw` call
  `reconcile(line, valid_from, min(valid_to, today + 6))`; `reconcile` already starts at today. They lock only
  the trips of that range.
- **Nothing writes a trip after the window.** Publication and the `trip-window` task generate within it.
  `recompute_line` and `rebuild` only change trips that are stored. The capacity override needs a stored trip.
- **No trip exists yet in any environment**: the system is still in development and no schedule has been
  published outside tests. So no trip generated by the earlier 90-day publication needs handling.
- **Line edits and disruption writes keep updating stored trips in their own transaction** (`recompute_line`,
  `rebuild`), as today. Their cost was the reason to defer work to a job. Since stored trips now lie only within
  the window, that cost is now at most about 420 trips for a line with 60 runs a day.

Every write is therefore bounded by the window: a staff action, a job run and a disruption.

Alternatives:

- Rejected: let staff schedule actions reconcile the schedule's whole range. Once no trip is stored after the
  window there is nothing there to reconcile.
- Rejected: apply line edits and disruptions only in the hourly job. A cancellation would show the trip as running
  for up to an hour (FR-DIS-04, FR-INF-07), its notification would miss the 60 s target (NFR-PRF-03), and the
  same rule would run in two places.

### TD-004: Projected trips are computed by the planner, as the window will generate them

Serves: FR-INF-04, FR-INF-05, FR-INF-07, FR-DIS-04, FR-DIS-05.

`TripPlanner.project(line_id, first, last, now)` reads what it needs for the line once: status, current stops,
published schedules over the range, covering disruptions and, for the days of the range within the window only,
the `(schedule_trip_id, service_day)` of the line's stored trips. For each day from today in Lisbon, it takes the
winning schedule's template trips that have no stored trip on the day, in any status, and whose first stop is
after now. That is the rule of `_missing`, shared rather than copied. It computes their stop times with
`stop_times` and applies `effects.apply`, writing nothing. After the window no stored trip is read, because none
is stored there (TD-003), so every template trip of the winner is projected.

Projected trips cover the window's days too (review of PR #168). A day enters the window at Lisbon midnight but is
stored only by the next `trip-window` run, up to an hour later, and not at all while the worker is down.
Projecting only after the window left those days empty on the line page (FR-INF-05), although the schedule and the
planner already know their trips. Projecting what the next run will generate fills them, and the rule yields
nothing for a day once the run has stored it.

This is the computation that generation and reinstatement do when the day enters the window: the same winner, the
same stop-time function and the same effects. `test_fr_inf_05_projection_matches_what_the_window_later_generates`
holds the two together. A disruption that names trips cannot name a projected one, so only disruptions that match
by line, stop and time apply.

`TripService.list_trips` receives the planner as a `TripProjection` protocol through its constructor, wired in
`core/trips/api.py`, as `NetworkService` receives `TripRecompute`. `core/trips/` thus does not import the
planner's internals, and its unit tests use a fake.

- Rejected: compute projected trips in `core/trips/` from the timetable read. It would repeat the winner and
  effects rules, and the two could drift apart.
- Rejected: document the gap as an accepted limit. The line page would lose the newest day for up to an hour every
  night, and every day the worker misses.
- Rejected: run the task at Lisbon midnight. It shortens the nightly gap, but not a worker outage or a failed run.

### TD-005: Contract: opt-in `include_projected`, a separate item schema, cursor version 2

Serves: NFR-COM-03, NFR-COM-08, FR-INF-05.

- `include_projected` (`true`/`false`, default `false`). It requires `service_day_to` and cannot be combined with
  `updated_since`; either answers `400 VALIDATION_ERROR`, because catch-up reads must only see stored trips.
- `TripPage.items` becomes `oneOf: [Trip, ProjectedTrip]`. `ProjectedTrip` has `projected` (const `true`),
  `line_id`, `schedule_id`, `schedule_trip_id`, `service_day`, `status` (`scheduled` or `cancelled`),
  `capacity` and `stops`. The `Trip` schema, and therefore every event, is unchanged.
- With `include_projected=true`, the stored part covers the requested days within the window. The projected part
  covers the requested days from today: within the window only the template trips not stored yet, after it all
  of them (TD-004).
- The projected part reads stored trips after the stored part does. A trip committed in between is therefore
  left out, never listed twice, and no response holds a template trip and day both ways. A trip stored while a
  client pages may be missing from the later projected pages; the next request lists it. Web's merge needs no
  change.
- Order: the stored trips as today, then the projected trips by service day, first departure, `line_id` and
  `schedule_trip_id`. One `limit` covers both, so a page can hold the last stored trips and the first projected
  ones.
- A cursor into the projected part is version 2, `{"v": 2, "d": day, "m": departure_minutes, "l": line_id,
  "s": schedule_trip_id}`, encoded like version 1. Cursors of version 1 keep their meaning. The projected part
  starts at `max(service_day_from, today)` instead of the day after the window; the cursor format is unchanged.
  A page of projected trips reads the lines matching the filter (the line, or the active lines serving the stop)
  once for the remaining range, plus their stored trips' keys for the remaining days within the window, and stops
  at `limit + 1` items. A later page is recomputed from the schedules published at
  that time, and the spec accepts that.
- `publishSchedule` and `listTrips` descriptions state the window.

Alternatives:

- Rejected: projected trips by default. Old clients would receive items without `trip_id`: web's merge would
  collapse them, and staff screens would offer actions on them. The parameter keeps every existing caller
  unchanged (NFR-COM-08, invariant 12).
- Rejected: deterministic ids derived from schedule, template trip and day. They break the "random UUIDs" naming
  rule, and staff actions still could not target an unstored trip.
- Rejected: a separate endpoint per line. Web would page and merge two lists, and the stop filter would be
  repeated.

### TD-006: Web shows projected trips on the line page only

Serves: FR-INF-04, FR-INF-05, FR-INF-07.

- `listTripsInRange` takes `includeProjected` and merges projected items by
  `schedule_trip_id + service_day`. Stored trips still merge by `trip_id`.
- `LinePage` asks for projected trips. It renders them like stored trips, marked "planned" through a translation
  key, without the link to `/trips/{trip_id}`, and highlights the disruptions of their line and stops. Projected
  trips can also come for a date within the window that core has not generated yet (TD-004); the page renders
  them the same way, with no web change.
- Staff pages (trips, disruptions, occupancy, activity) do not pass the parameter, so they list only trips they
  can act on.
- `staff.schedule.publishQuestion` says that trips are generated for the next 7 days and then day by day.

### TD-007: ADR-017

The window and the job change when trips exist for ticketing, notification and web. ADR-017 "Rolling trip
window" records TD-001, TD-002 and the projected trips of TD-004 and TD-005. It updates the trip-generation line
of ADR-013's Context. It was written as ADR-015; #160 merged first with
`015-web-end-to-end-and-accessibility-testing.md`, and open PR #177 proposes `016-broker-access-control.md`, so it
became ADR-017, the next number no open PR claims. This change checks the numbering again just before merge.

The team accepts ADR-017 through an approving review of PR #168 by a non-author. Its Status then becomes
Accepted in this PR, and review.md records the reviewer and date.

### TD-008: Test strategy

Serves: NFR-MNT-01, NFR-PRF-05.

- **Unit** (`core/tests/test_schedule_service.py`, `core/tests/test_trip_window.py`,
  `core/tests/test_trip_api.py`), with fakes and an injected clock:
  - publication within the window;
  - the window following the Lisbon date in winter and summer time;
  - a repeated run, missed runs, and a deactivated line;
  - the backoff on `ConcurrentChange`;
  - projection: effects, overrides, stored trips after the window left out, DST and past midnight, paging and
    cursor version 2, and `400` on bad combinations;
  - the projection compared with what the window later generates;
  - a day that has entered the window but is not stored, a worker outage, today's undeparted runs, and no
    response listing a trip both stored and projected.
- **Integration** against PostgreSQL (`core/tests/integration/test_trip_window.py`, additions to
  `test_schedule_endpoints.py` and `test_trip_endpoints.py`): the task over simulated days, a publication racing
  the task, the database stopped during a run, paging stored and projected trips end to end, and a day of the
  window projected, then stored after a run.
- **Contract:** `listTrips` responses validate against `core-v1.yaml`, including `ProjectedTrip`.
- **Web:** `coreNetwork` merge and `LinePage` rendering of projected trips.
- **Performance:** projection after the window reads no stored trips, so the nominal seed needs no change.
  `make test-performance` requests 31 projected days of one line, from day 8 on, with `limit` 100, and holds the
  p95 to 200 ms. The query-plan check also covers a projected read within the window. The publication time for
  60 runs a day on a 25-stop line is measured again with the PR #98 method and recorded in review.md.

### TD-009: A schedule's window may span up to one year

Serves: FR-NET-04, FR-NET-05.

The 90-day limit comes from TD-003 of `add-core-schema-and-contracts`, which generated a schedule's whole window
at publication. Since a publication now touches at most 7 days (TD-003), the window's length no longer costs
anything at publication, line edit or disruption write. The limit becomes 366 service days
(`valid_to - valid_from < 366`). That covers an annual timetable, leap years included, and still rejects a
mistyped year (FR-NET-05). `valid_to` stays required.

- **Core:** `MAX_WINDOW_DAYS = 366` in `core/schedules/service.py`, still answering `422 INVALID_SCHEDULE`.
- **Database:** migration `013_schedule_window_year.sql` replaces `schedules_window_check` with the 366-day
  check. Migrations are never edited, so `005` stays as it is.
  - It is compatible with the previous release, which still enforces 90 days in its service and so writes
    nothing the new check rejects.
  - The rollback restores the 90-day check. It fails, changing nothing, while a schedule longer than 90 days
    exists, as the rollback of `005` refuses while template trips exist. Before rolling back, such schedules
    have to be withdrawn and shortened by hand.
- **Contract:** the 90-day mentions in `core-v1.yaml` (`createSchedule`, `INVALID_SCHEDULE`) become 366 days.
  This is not a breaking change: every window valid before is still valid.
- **Web:** `MAX_WINDOW_DAYS` in `web/src/staff/rules.ts`, and the three texts in `en.ts` and `pt.ts` that name 90
  days.

Alternatives:

- Rejected: no limit. A typo such as `2062` would be accepted, and an end date far ahead has no use.
- Rejected: open-ended schedules without `valid_to`. That is a breaking contract change, and the winning
  schedule, overlap conflicts and the timetable would all have to handle a missing end.

### Cross-component interactions

No new path. Core writes `core.trip.scheduled`, and `core.trip.withdrawn` and `core.trip.reinstated` when a
day's winning schedule changes, through its outbox, as at publication: asynchronous, because no caller waits for
them (NFR-COM-04). Ticketing and notification already consume all three. Generated trips notify nobody, because
notification ignores `core.trip.scheduled`. Consumers already deduplicate on `event_id` (NFR-COM-06). Web reads
`listTrips` over REST with its existing consultation timeout and retry (200 ms, 1 retry). No operation spans
components.

### Data

The only migration is `013_schedule_window_year` (TD-009). Trips keep their lifecycle and retention (`docs/data-retention.md`). Projected trips are never
stored.

## Risks / Trade-offs

- [Staff cannot cancel, delay or override the capacity of a single trip more than 7 days ahead] → Line- and
  stop-scoped disruptions still apply when the trip is generated. The staff screens list only stored trips. The
  ADR names the limit.
- [The worker stays down for more than 6 days] → Today's trips would be missing, and ticketing could not
  validate them. ADR-013 turns the worker unhealthy after 5 failed runs. No alert covers the worker yet: #141's alerts
  watch the broker and its queues only, as ADR-017 says. Follow-up issue: #175.
  Publication still generates the window immediately. The line page still shows the missing days as planned
  (TD-004).
- [A line that fails with an unexpected error stops the pass] → A line leaves the queue only after its commit
  (TD-002), so a line raising an error outside `expected_errors` is first again on every retry, and no later
  line's window is extended. After 5 failed runs the worker turns unhealthy (ADR-013). Projected trips keep the
  line page filled, but ticketing cannot validate trips that are never stored (NFR-AVL-02). Follow-up issue
  #176: after repeated failures, move the line to the end of the pass and log it.
- [A projected trip shows times that later change] → It is labelled planned, and it is computed from the current
  schedule and disruptions on every request, so it is never staler than the request.
- [A trip stored while a client pages] → It may be missing from the later projected pages, never listed twice
  (TD-005). The next request lists it.
- [Projection is slower than a stored read] → It is bounded per page and measured against the 200 ms budget
  (TD-008). Within the window it adds one read of stored trips' keys for at most 7 days per line, covered by the
  query-plan check. On the shared development machine the p95 followed other load (193.9 to 232.1 ms) and
  matched the code from before the window-day projection, so the p95 check is deferred to issue #185 (review.md).
- [Trips stored after the window would need handling if they existed] → None exists, because no schedule has
  been published outside tests. Withdrawing such trips would not be harmless: notification treats
  `core.trip.withdrawn` and `core.trip.reinstated` as a `schedule_change` (`notification/events/matching.py`), so
  every follower of the line would be notified for each trip. ADR-017 records this, should the window ever be
  shortened on a system that has trips.

## Migration Plan

1. Deploy as usual. Publications, including those of the demo data (#148), then generate only the window, and
   the `trip-window` task adds each day as it enters it.
2. From then on, publications generate 7 days, and each day is added within an hour of Lisbon midnight.
3. Rollback: deploy the previous image. Trips generated by the window are ordinary trips, so nothing needs
   repair. But the previous release generates only at publication, and repeating a publication changes nothing,
   so the days the window had not reached would have no trips. Before rolling back, run the new image's one-off
   `python -m core.trip_window --through-schedule-end` in the `core-worker` container. It calls `reconcile` for
   every active line up to the end of its published schedules, with the same locks as the task, and generates
   the missing trips. The runbook in ADR-017 states this.
