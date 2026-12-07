# Design

## Context

`web` has the application shell, a History API router with exact paths, `I18nProvider` (`en`/`pt`), `BackendClient` (consultation profile: 200 ms per attempt, one retry after 50 ms on `503` or a network failure) and the account screens. `/lines` is a placeholder. Core specifies the consultation reads in `contracts/openapi/core-v1.yaml`. Core's TD-007 separates "what is planned" (`getLineTimetable`) from "what is actually running" (`listTrips`, `getTrip`, `listStopDepartures`), and TD-008 gives each disruption its expanded scope (`line_ids`, `stop_ids`, `trip_ids`). See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Passenger screens for FR-INF-01 to FR-INF-09 against `core-v1.yaml`, with no account.
- Disruptions highlighted wherever an affected line, stop or trip is shown (NFR-USA-02).
- Lisbon times, including trips past midnight and daylight-saving changes (NFR-DAT-03).
- Screens that stay usable when core or the disruption read fails (NFR-AVL-03).

**Non-Goals:**
- Maps or stop coordinates (external map integration is deferred in the project context).
- Journey planning and predicted arrival times (deferred in the project context).
- Live push updates. Departures refresh manually (Invariant 8).
- Subscribing to a line, stop or trip from these screens (#60).
- End-to-end tests on the deployed system and a full accessibility audit (#62).

## Decisions

### TD-001 — One typed client for the consultation reads

Serves: FR-INF-01 to FR-INF-09, NFR-COM-05

`CoreNetworkClient` (`web/src/api/coreNetwork.ts`) wraps the existing `BackendClient` with one method per operation of `core-v1.yaml` and the schema types. Screens load data through a small `useResource` hook that exposes `data`, `error`, `loading` and `reload`.

- **Communication**: synchronous REST over `fetch` to core through the nginx `/api/core/` proxy. A passenger waits for the answer on screen, and these are reads (NFR-COM-04). Contract: `contracts/openapi/core-v1.yaml`.
- **Timeouts and retries**: the consultation profile from the project context: 200 ms per attempt, one retry after 50 ms, 450 ms worst case (NFR-PRF-01). All calls are idempotent `GET`s, so the retry is safe (NFR-COM-06).
- **Dependency down**: after the retry, the screen shows a translated message with the `correlation_id` and a retry action. It does not poll (NFR-COM-05, NFR-AVL-03). `LINE_NOT_FOUND`, `STOP_NOT_FOUND`, `TRIP_NOT_FOUND` and `VALIDATION_ERROR` (a malformed id in the URL) show "does not exist", with no retry.
- **Consistency**: reads only, with no multi-component operation (NFR-COM-07 does not apply).
- **Trips for a day**: `listTrips` pages by an opaque cursor ordered by `updated_at`. The client follows `next_cursor` (at most 5 pages of 500), keeps the newer snapshot when a trip appears twice (core TD-014), and orders trips by departure from the first stop.
- **No token**: consultation calls never carry `Authorization`, even when a session exists (FR-INF-09).

Alternatives considered:
- **`fetch` calls inside each screen**: rejected. They would repeat URL building and error handling (DRY) and bypass the shared timeout, retry and correlation handling.
- **An app-wide cache of lines, stops and disruptions**: rejected for now (KISS). Disruptions change while a passenger is looking, and per-screen loads keep every screen's freshness obvious. Lines and stops are small reads within the 500 ms target.

### TD-002 — Planned schedule and running trips as separate sections

Serves: FR-INF-04, FR-INF-05, FR-INF-06, FR-INF-07

The line screen shows the schedule for a selected date from `getLineTimetable` as a table of stops by template trips, with the disruption notices the endpoint returns. Below it, it shows the trips running that day from `listTrips`, each with its departure, status and a link to the trip screen. The trip screen shows the scheduled and expected time at every stop. The stop screen shows `listStopDepartures`. This follows core's TD-007: the timetable works for any date in a published schedule's window, including dates whose trips are not generated yet.

Template stop times carry only a `sequence`. The table names each row from the line's current stop sequence, and falls back to `#<sequence>` when the line no longer has that sequence.

Alternatives considered:
- **Build the schedule from generated trips only**: rejected. It would show nothing for dates before trip generation and would mix planned and running times, which TD-007 keeps apart.
- **One grid of every trip and stop with expected times**: rejected for phone screens (NFR-USA-01). A trip's full detail is one tap away.

### TD-003 — Highlight disruptions from their expanded scope on the client

Serves: FR-INF-07, NFR-USA-02, NFR-AVL-03

Each screen loads `listDisruptions` once and marks a line, stop or trip when an active or planned disruption lists it in `line_ids`, `stop_ids` or `trip_ids`. The badge says "Disruption" (active) or "Planned disruption" plus the types, so the highlight does not rely on colour (WCAG 2.1 AA 1.4.1). Trips also show their own state from the trip snapshot: cancelled, not running (withdrawn), delayed with the largest delay in minutes, diverted, and stops not served with the alternative stop. If the disruption read fails, the screen still renders its main content with a notice and a retry action (Invariant 7).

The disruptions screen sends the line and stop filters to core (`line_id`, `stop_id`) and shows only `active` and `planned` items (FR-INF-08: active and upcoming).

Alternatives considered:
- **One disruption request per shown item**: rejected (N+1 requests on a line with dozens of trips).
- **Disruption flags on line, stop and trip responses**: rejected. It would be a coordinated contract change with core for data the expanded scope already provides.

### TD-004 — Lisbon time through `Intl`, relative to the service day

Serves: NFR-DAT-03, FR-INF-04, FR-INF-05, FR-INF-06

`web/src/format/time.ts` formats instants with `Intl.DateTimeFormat` in `Europe/Lisbon`, which applies the daylight-saving rules. A trip time whose Lisbon date is after the trip's `service_day` shows "(next day)". Schedule local times may pass 24:00 (`24:35`) and show as `00:35 (next day)`. The schedule's default date is the Lisbon date of the injected clock (`App`'s `nowSeconds`), not the UTC date, so tests use no real clock.

Alternatives considered:
- **A time-zone library (Luxon, date-fns-tz)**: rejected. `Intl` covers this with no new dependency.
- **Fixed offsets**: rejected. They are wrong for half of the year.

### TD-005 — Path parameters in the existing router

Serves: FR-INF-02, FR-INF-03, FR-INF-05, NFR-USA-01

`matchRoute("/lines/:lineId", path)` in `web/src/router.tsx` adds detail routes to the History API router, and screens get the client and navigation from a `ConsultationProvider`. A navigation link stays active on its detail pages. Detail screens are keyed by id, so moving between two stops starts a fresh load.

Alternatives considered:
- **React Router**: rejected. It adds a dependency for four parameterised paths that the shell's router handles with a 20-line matcher.

## Risks / Trade-offs

- [Core consultation endpoints are `x-implemented: false` until FEAT-CORE-05] → Against today's core, those screens show the "unavailable" or generic error. The trip screen and the line's trips work already (FEAT-CORE-01). Mitigation: component tests use fetch doubles built from the `core-v1.yaml` schemas and examples. Live checks follow FEAT-CORE-05 and #62.
- [Template rows named from the current stop sequence] → After a line's sequence changes, an older schedule may name rows differently (core TD-005). Mitigation: the fallback `#<sequence>` and the trips section, which names stops from each trip's own `stop_id`.
- [Deactivated stops are not listed by `listStops`] → Their names cannot be resolved. They show as "Stop no longer in service".
- [Next-departure times carry no date] → Departures after midnight show "(next day)" only relative to their own scheduled date. The list holds the next 10 departures, so this is rarely visible.

## Migration / Rollback Plan

All changes are within `web/`, with no contract, migration or deployment change. Rollback is redeploying the previous web image.
