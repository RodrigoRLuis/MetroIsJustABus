# Design

## Context

`/staff` in `web/src/App.tsx` shows a placeholder to the staff role and an access notice to everyone else. Core serves the staff operations for stops, lines, schedules and trip capacity under `/api/v1/admin/` in `contracts/openapi/core-v1.yaml`, and implements them on `main` (#93, #98). Each operation needs a bearer token with role `staff`. Core answers `401` without a valid token and `403 FORBIDDEN` for another role. The web client (`web/src/api/client.ts`) defaults to the consultation profile: 200 ms per attempt, and one retry after 50 ms for a `GET` only. See `proposal.md` for the motivation.

## Goals / Non-Goals

**Goals:**
- Staff manage stops, lines, schedules and trip capacity from the browser, with the rules and errors of the contract.
- Only the staff role sees the screens, and core stays the authority on the role.

**Non-Goals:**
- Disruptions, ticket types, ticket and validation consultation, occupancy and past activity. They are the rest of #61, waiting on #116, #126 and #124.
- Editing a draft schedule: the contract has no update operation. Staff withdraw the draft and create a new one.
- Reactivating a stop or a line: deactivation is permanent in the contract.

## Decisions

### TD-001: One staff area, shown to the staff role only, with core as the authority

Routes are `/staff` (the menu), `/staff/stops`, `/staff/lines`, `/staff/schedules`, `/staff/schedules/:scheduleId` and `/staff/trips`. Every one of them shows the existing access notice unless the token's role is `staff`. The role in the token is only a hint (invariant 2): every admin call sends the token, and core decides.
- A `401` from core ends the session through `expireSession`, as the ticket screens do.
- A `403` shows the access notice.

Serves FR-ACC-04 and NFR-SEC-01.

- Rejected: one page with tabs. Separate routes let a link or a reload open one screen, and they keep each component small.
- Rejected: hiding the screens without asking core. The client cannot prove a role.

### TD-002: Staff writes wait 10 s and are never retried automatically

Admin reads keep the consultation profile (200 ms, one retry). Writes take up to 10 s per attempt and are not retried by the client: `BackendClient` retries only a `GET`.
- **Why 10 s:** a publication writes up to 90 days of trips and their events in one transaction (risk in `add-schedules-and-trips`).
- **Unconfirmed write:** a timeout, a lost response or a `503` leaves a write unconfirmed. The screen says so, reloads its list and offers to send it again.
- **Retries that are safe:**
  - **Updates:** a repeated update sends the same values, and core answers with the current state.
  - **Deactivation, publication, withdrawal and capacity:** core makes these idempotent.
- **Creates:** no operation takes an idempotency key, so the screen asks staff to check the reloaded list before creating again.
- **Conflicts:** a `409 CONCURRENT_CHANGE` changed nothing, so it offers the same retry.

Serves NFR-COM-05 and NFR-COM-06.

- Rejected: the 200 ms consultation timeout for writes. Publications would time out while still committing.
- Rejected: an automatic retry of a create. It could create the same stop, line or schedule twice.

### TD-003: Lists come from the admin reads and reload after every write

The stop and line lists use `GET /api/v1/admin/stops` and `GET /api/v1/admin/lines`. They include deactivated items, so they are shown as read-only with their status. The line editor picks from active stops only, since core rejects a deactivated one with `STOP_NOT_ACTIVE`. Each successful write reloads the list it changed, and staff can reload by hand. There is no polling (NFR-AVL-03).

Serves FR-NET-01, FR-NET-02 and NFR-AVL-03.

- Rejected: the public lists. They hide deactivated items, which staff need to see.

### TD-004: The browser checks the contract's rules before sending; core stays the authority

Before sending, the line editor checks the `LineStops` rules:
- at least two stops;
- the first stop at `0` minutes;
- travel minutes that never decrease and are at most `1440`;
- no stop twice in a row.

A sequence that visits a stop again (circular or out-and-back) is valid, but it asks staff to confirm, as #61 asks. The schedule form checks:
- at least one weekday;
- `valid_to` not before `valid_from`, and a window of at most 90 days (TD-003 of `add-schedules-and-trips`);
- at least one template trip, each with a departure from `00:00` to `23:59` and a capacity of at least 1.

Core still answers `400 VALIDATION_ERROR` or `422` for anything the browser missed. The screen shows the translated message for the error code, with the correlation id. A known business code (`LINE_CODE_TAKEN`, `STOP_IN_USE`, `LINE_IN_USE`, `STOP_NOT_ACTIVE`, `LINE_NOT_ACTIVE`, `INVALID_SCHEDULE`, `SCHEDULE_CONFLICT`, `SCHEDULE_STATE_INVALID`, `TRIP_STATE_INVALID`) gets its own message. An unknown code shows the generic message with the code.

Serves FR-NET-02, FR-NET-03, FR-NET-04 and FR-NET-05.

- Rejected: relying on core's `400` only. Staff would lose their input context for mistakes the form can name.

### TD-005: Times are the contract's local times; nothing is converted by hand

Departures are typed as `HH:MM` and sent as typed: a Lisbon local time of the service day. Schedule dates are plain dates. The schedule screen shows core's computed `local_time` for each stop. A time past `24:00` is shown as the next day through `scheduleClockTime`, so a trip running past midnight reads correctly. Trip instants on the trips screen are shown in Lisbon through `lisbonClockTime`, which applies the daylight-saving rules of `Intl`.

The trips screen offers a capacity change only for a trip that is `scheduled` and whose first stop's `expected_at` is after now, by the injected clock. That is core's rule (TD-009 of `add-schedules-and-trips`), and core still answers `422 TRIP_STATE_INVALID` if the trip started meanwhile; the screen then reloads the trips.

Serves FR-NET-03, FR-NET-04, FR-OCC-01 and NFR-DAT-03.

- Rejected: converting departures to UTC in the browser. The contract defines them as local times, and core applies the zone.

### Interactions across components

| Interaction | Mode, and why | Contract | Timeout / retries | Dependency down | Duplicates | Consistency |
|-------------|---------------|----------|-------------------|-----------------|------------|-------------|
| web -> core: admin reads | sync: staff need the data to act | `contracts/openapi/core-v1.yaml` | 200 ms, one retry after 50 ms | error with correlation id and a manual retry; the rest of the app keeps working | reads are safe to repeat | none needed |
| web -> core: admin writes | sync: staff need the result to continue (NFR-COM-04) | `contracts/openapi/core-v1.yaml` | 10 s, no automatic retry (TD-002) | "not confirmed" with the correlation id; list reloaded; manual retry | updates, deactivation, publication, withdrawal and capacity are idempotent in core; creates are never retried automatically | core's single transaction per request |

### Data

Web stores no new data. The staff token stays where `AuthContext` keeps it.

## Risks / Trade-offs

- [A create times out but commits, and staff create it again] → The screen reloads the list and asks staff to check it before retrying (TD-002). Core rejects a second line with the same code (`LINE_CODE_TAKEN`).
- [A long publication blocks the screen for up to 10 s] → The button shows progress and is disabled. Other screens keep working.
- [The browser's rules drift from core's] → They are written from the contract's schemas. Core still validates, and its error is shown.

## Migration Plan

None: this is a web-only release. Rolling back redeploys the previous web image. `/staff` then shows the placeholder again.

## Open Questions

None.
