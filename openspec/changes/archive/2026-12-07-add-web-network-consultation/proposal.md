# Proposal

## Why

Issue #58 (FEAT-WEB-03) asks for the passenger screens that consult the network without an account: lines and their stops, stop search with the lines serving each stop, a line's schedule for a date, trips with the expected time at each stop, next departures at a stop, and active and upcoming disruptions filtered by line or stop. Affected lines, stops and trips must be highlighted everywhere they appear. Core already specifies these reads in `contracts/openapi/core-v1.yaml`, so `web` can build against the versioned contract now.

Requirements: FR-INF-01 (Must), FR-INF-02 (Must), FR-INF-03 (Must), FR-INF-04 (Must), FR-INF-05 (Must), FR-INF-06 (Should), FR-INF-07 (Must), FR-INF-08 (Must), FR-INF-09 (Should), NFR-USA-02 (Should), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-04 (Could), NFR-AVL-03 (Should), NFR-COM-05 (Must), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Add a typed `CoreNetworkClient` (`web/src/api/coreNetwork.ts`) for the consultation reads of `core-v1.yaml`: lines, a line, a line's timetable for a date, stops and stop search, a stop, next departures at a stop, disruptions filtered by line or stop, a trip, and a line's trips for a service day. The calls send no token.
- Add the screens `/lines` (lines and stop search), `/lines/:lineId` (stop sequence, schedule for a date, trips that day), `/stops/:stopId` (lines serving the stop, next departures), `/trips/:tripId` (scheduled and expected time at each stop) and `/disruptions` (filtered by line or stop), plus a "Disruptions" navigation link.
- Highlight affected lines, stops and trips with a text badge on every screen, and show cancelled, withdrawn, delayed and diverted trips and stops not served.
- Show every instant in `Europe/Lisbon`, marking times after midnight as the next day relative to the service day.
- Keep each screen usable when core or the disruption read fails: a translated error with the correlation ID and a retry action.
- Add path-parameter routes to the existing router, `en`/`pt` translations, styles, and Vitest tests.

## Capabilities

### New Capabilities

- `passenger-information`: consultation of lines, stops, schedules, trips, next departures and disruptions by passengers without an account, with disruptions highlighted wherever an affected line, stop or trip is shown (FR-INF, NFR-USA-02).

### Modified Capabilities

None.

## Impact

- **Owning component**: `web` owns the requirements added here (`web/src/api/`, `web/src/consultation/`, `web/src/format/`, `web/src/router.tsx`, `web/src/App.tsx`, `web/src/i18n/`, `web/src/styles.css`). FR-INF belongs to core, which serves the data; FEAT-CORE-05 implements those endpoints and adds its server-side requirements to the same capability.
- **Contracts**: consumes `contracts/openapi/core-v1.yaml` (`listLines`, `getLine`, `getLineTimetable`, `listStops`, `getStop`, `listStopDepartures`, `listDisruptions`, `listTrips`, `getTrip`) and the schemas `line-v1`, `stop-v1`, `trip-v1` and `disruption-v1`. No contract change. Only `listTrips` and `getTrip` are implemented in core today (FEAT-CORE-01); the others are `x-implemented: false` until FEAT-CORE-05.
- **Other components**: none. No event, migration or new communication path.
- **Tests**: Vitest unit tests (`web/src/api/coreNetwork.test.ts`, `web/src/format/time.test.ts`) and component tests (`web/src/consultation/consultation.test.tsx`) against contract-shaped fetch doubles. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none. `web/nginx.conf` already proxies `/api/core/`.
- **Documentation**: none beyond this change.
