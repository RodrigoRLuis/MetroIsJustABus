# Design

## Context

`TimetableView` in `web/src/consultation/LinePage.tsx` builds one row per `sequence` found in the template trips' stop times. It names each row through a `sequence -> stop_id` map built from `GET /api/v1/lines/{line_id}`. When that map has no entry, the row shows `#<sequence>`. Stop names come from `GET /api/v1/stops` through `useStopName`. In #98, core's `TemplateStopTime` gains a required `stop_id`, taken from the line's stop sequence when core computes the timetable. See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Name the schedule rows from the timetable response alone (FR-INF-04).

**Non-Goals:**
- Changing the stop list, the trip list or any other read on the line screen.
- Showing the schedule when the line read fails. The line screen still needs the line for its heading and stop list.

## Decisions

### TD-001 — Rows from the template stop times

Serves: FR-INF-04, FR-INF-05

The rows are the distinct `sequence` values of the template trips, in ascending order. Each row's stop is the `stop_id` of the first template stop time with that `sequence`. Core computes every template trip from the same line sequence, so all template trips agree. A circular or out-and-back line that visits a stop twice gets two rows, one per `sequence`, both named after that stop. The disruption highlight of each row uses the same `stop_id`.

- **Communication**: unchanged. `GET /api/v1/lines/{line_id}/timetable?date=` through the existing consultation profile of `BackendClient`. Contract: `contracts/openapi/core-v1.yaml`, `TemplateStopTime`.
- **Timeouts and retries, duplicates, dependency down, consistency**: unchanged from the network consultation design. The change only reads another field of the same response.

Alternatives considered:
- **Keep the `sequence -> stop_id` map from the line read**: rejected. It depends on two responses agreeing (issue #104).
- **Use the stop time's `stop_id` and fall back to the line read when it is missing**: rejected. `stop_id` is required in the contract this branch builds on, so the fallback would be dead code.

## Risks / Trade-offs

- [This branch depends on #98] → It is built on `feat/add-schedules-and-trips` with `main` merged in, and can only merge after #98. If #98 changes `TemplateStopTime` again, this change is updated before merging.

## Migration Plan

No data or deployment change. Rollback is redeploying the previous `web` image.

## Open Questions

None.
