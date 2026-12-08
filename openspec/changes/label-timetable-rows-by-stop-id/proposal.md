# Proposal

## Why

Issue #104 is a follow-up from FEAT-CORE-05 (#52). The line screen names each row of a line's schedule by looking up the row's `sequence` in the line's current stops from `GET /api/v1/lines/{line_id}`. This works only while the timetable and the line read agree. If staff change the line between the two reads, a row gets the wrong stop, or shows `#<sequence>` when the line no longer has that position. The schedules change (#98, `add-schedules-and-trips`) gives each `TemplateStopTime` in `core-v1.yaml` its own `stop_id`. The timetable can then name its rows without the line read.

Requirements: FR-INF-04 (Must), FR-INF-05 (Must), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Name each schedule row on the line screen from the `stop_id` of its template stop times, still ordering rows by `sequence`. The line's current stops are no longer used to name the rows.
- Add `stop_id` to the web's template stop time type and the required `departure` to its `TemplateTrip` type (`web/src/api/coreNetwork.ts`), as in #98's contract. Update the timetable fixtures to match.
- Add a Vitest test in which the timetable's `stop_id`s, not the line's sequence, decide the row labels.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `passenger-information`: adds a requirement that the schedule's rows are named by each template stop time's `stop_id`.

## Impact

- **Owning component**: `web` (`web/src/consultation/LinePage.tsx`, `web/src/api/coreNetwork.ts`, `web/src/test/networkFixtures.ts`, `web/src/consultation/consultation.test.tsx`).
- **Contracts**: consumes `TemplateStopTime.stop_id` in `contracts/openapi/core-v1.yaml` as changed by #98. This branch is built on #98's branch, so it merges after #98. No contract change here.
- **Other components**: none. Core already computes the template stop times from the line's stops.
- **Tests**: Vitest component tests against contract-shaped fetch doubles. Checking on the deployed system needs #98 and #105, and belongs to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
