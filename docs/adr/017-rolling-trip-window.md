# ADR-017: Rolling Trip Window

- Status: Accepted (approving review by RodrigoRLuis on PR #168, 2026-12-10)
- Date: 2026-12-10
- Number: 017. Written as 015; #160 merged first as [015](015-web-end-to-end-and-accessibility-testing.md), and
  #177 then merged as [016](016-broker-access-control.md), so this ADR takes the next number. Checked again
  against `main` and the open PRs just before merge, on 2026-12-10: no other ADR claims 017.
- Change: `add-rolling-trip-generation` (issue #100), design TD-001 to TD-005, TD-009
- Builds on: [ADR-013](013-core-background-worker.md), whose worker runs the task

## Context

Publishing a schedule generated every trip of its window, up to 90 days, in one request, and each trip wrote one
`core.trip.scheduled`. For a line with 60 runs a day that was 5,400 trips and 5,400 events per request: publication
took 3.9 s to 26 s on PR #98, and the events queued up in front of the notifications behind them (NFR-PRF-03). A line
edit recomputed every unstarted trip of the line in the same way. TD-010 of `add-schedules-and-trips` deferred a
rolling job until core had a periodic loop; [ADR-013](013-core-background-worker.md) now provides it.

## Decision

1. **Core stores trips only within a window of 7 Lisbon service days**: today in `Europe/Lisbon` and the 6 days
   after it. The window is the constant `TRIP_WINDOW_DAYS` in `core/schedules/planner.py`, not a setting: it is a
   product rule, the same in every environment. 7 days bound a line with 60 runs a day to about 420 trips, and
   leave six days of generated trips if the worker stops, so ticketing can validate today's trips without it.
2. **The `trip-window` task of `core-worker` reconciles one active line per run, every hour.** A pass reads the
   active lines with a published schedule covering a day of the window, by id. Each run takes the next line and, in
   one transaction, locks the line, then its trips of the window, then reads now and reconciles the window as a
   publication does: the highest-priority schedule wins each day, the other schedules' unstarted trips are
   withdrawn, the winner's are reinstated or generated, each with the effects of the disruptions that cover it
   and one event. The relay runs between two lines, so their events are published at once.
3. **Missed runs need no bookkeeping.** Every run reconciles the whole window, not only the day that has just
   entered it. A repeated run finds nothing missing and writes nothing (NFR-COM-06). A missed run, or a worker
   stopped for days, is made up by the next run for every day of the window; days before today and runs that have
   departed are never generated. A lock wait over 100 ms (a staff write holds the line) or an unavailable database
   rolls the line's transaction back, and the worker retries it after its backoff.
4. **Staff writes still update stored trips at once.** Publication and withdrawal reconcile only the days of the
   window; line edits and disruption writes recompute the stored trips in their own transaction, as before. Each is
   now bounded by the window.
5. **Trips not stored yet are listed as projected trips.** `GET /api/v1/trips?include_projected=true` computes
   them on each request, for each requested day from today, with the planner's own code: the winning schedule's
   template trips that have no stored trip on the day and a first stop after now (the rule generation applies), the
   line's current stops and the effects of the disruptions that match by line, stop and time. After the window
   these are all of the winner's template trips. Within it they are the trips of a day that has entered the window
   before the task stored it: up to an hour after Lisbon midnight, or for as long as the worker is down (TD-004).
   They are marked `projected: true` and have no `trip_id` and no `updated_at`, because they are not stored. The
   projected part reads stored trips after the stored part does, so no response lists a trip both ways; a trip
   stored while a client pages may be missing from the later pages until the next request. Without the parameter
   the list is unchanged, so ticketing, `updated_since` catch-up and the staff screens see stored trips only. The
   web line page shows them as planned.
6. **A schedule may span up to 366 days** instead of 90 (migration 013), since its length no longer costs anything
   at publication.

## Consequences

- **Staff cannot act on a single trip more than 7 days ahead.** Cancelling, delaying or overriding the capacity
  of one trip needs a stored trip. Line- and stop-scoped disruptions registered earlier still apply when the day
  enters the window: its trips are generated cancelled or diverted.
- **A projected trip may change before it is generated**, because it is computed from the current schedules and
  disruptions on every request. It is labelled planned, and it is never staler than the request.
- **Shortening the window on a system that has trips would notify passengers.** Trips stored after a shorter
  window would have to be withdrawn, and notification treats `core.trip.withdrawn` and `core.trip.reinstated` as a
  schedule change (`notification/events/matching.py`): every follower of the line would be notified for each trip.
  When this ADR was written no schedule had been published outside tests, so the 90-day publications left nothing
  to handle. A later change to `TRIP_WINDOW_DAYS` must handle this first.
- **The worker matters for trips, not only for events.** If it stays down for more than 6 days, today has no
  trips and ticketing cannot validate them. The worker turns unhealthy after 5 failed runs (ADR-013), which its
  container healthcheck shows; no alert of [ADR-014](014-observability-stack.md) covers it yet, since those watch
  the broker and its queues; issue #175 adds one. A publication still generates its window at once, and the line
  page still shows the days the worker has not stored, as planned trips.
- **A line that fails on every run stops the pass.** A line leaves the task's queue only after its commit, so a
  line whose run raises an error other than an unavailable database or a lock wait is first again on every retry,
  and no later line's window is extended. The worker turns unhealthy after 5 failed runs (ADR-013). Projected
  trips keep the line page filled, but ticketing cannot validate trips that are never stored (NFR-AVL-02).
  Follow-up: issue #176, which moves such a line to the end of the pass after repeated failures and logs it.
- **Events arrive in small batches.** `core.trip.scheduled` is written by the worker as well, a few per line each
  hour. Consumers already deduplicate on `event_id` and accept the event from any writer.

## Rollback runbook

The previous release generates trips only at publication, and repeating a publication changes nothing. After a
plain rollback, days the window had not reached would have no trips. Before deploying the previous image:

1. In the `core-worker` container of the current release, run
   `python -m core.trip_window --through-schedule-end`. It reconciles every active line up to the last day of its
   published schedules, a week per transaction, with the task's locks, and logs the number of trips generated. If
   it stops on an unavailable database or a lock wait (exit 1), run it again: lines already done stay done.
2. If a published schedule spans more than 90 days, withdraw it and publish a shorter one: the rollback of
   migration 013 refuses, changing nothing, while such a schedule exists.
3. Deploy the previous image as usual. Trips generated by the window are ordinary trips; nothing needs repair.

## Alternatives

- **A daily run just after Lisbon midnight.** A failed or missed run would leave the new day missing for a day.
- **Generate only the day that entered the window**, with a stored "generated up to" marker per line. Reconciling
  the window needs no marker and makes up any number of missed runs.
- **Reconcile all lines in one run.** With 20 lines it could hold the relay back for seconds, against ADR-013's
  bounded runs.
- **Apply line edits and disruptions only in the hourly task.** A cancellation would show the trip as running for
  up to an hour (FR-DIS-04, FR-INF-07) and its notification would miss the 60 s target (NFR-PRF-03).
- **Projected trips by default, or with derived ids.** Old clients would receive items without `trip_id`, and
  derived ids break the random UUID rule while staff actions still could not target them.
