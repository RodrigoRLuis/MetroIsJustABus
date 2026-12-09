# Proposal

## Why

Issue #61 (FEAT-WEB-06) asks for the staff screens that run day-to-day operations. `/staff` is a placeholder today. Core serves every staff operation for the network and its schedules in `contracts/openapi/core-v1.yaml`: stops and lines (#93), schedules and trip capacity (#98). This change builds those screens. The other parts of #61 wait for contracts that are not on `main` yet: the staff disruption list (#123, in #116), staff ticket reads and inactive ticket types (#125 and #90, in #126), and past activity (#124). They follow in later changes on the same issue.

Requirements: FR-NET-01 (Must), FR-NET-02 (Must), FR-NET-03 (Must), FR-NET-04 (Must), FR-NET-05 (Should), FR-OCC-01 (Must), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-AVL-03 (Should), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Add a typed `CoreAdminClient` (`web/src/api/coreAdmin.ts`) for the staff operations on stops, lines, schedules and trip capacity, sending the staff token. Writes get a longer timeout and no automatic retry.
- Replace the `/staff` placeholder with a staff area. It has a menu and four screens:
  - **Stops:** list every stop, deactivated ones included; create; edit an active stop; deactivate one.
  - **Lines:** list every line; create one with its stop sequence and travel times; edit the name and stops (the code is read-only); deactivate one.
  - **Schedules:** list per line; create a draft with its template trips; show a schedule with its computed stop times; publish or withdraw it.
  - **Trips:** list a line's trips for a service day; override the capacity of a trip that has not started.
- Check line stops, schedule windows and template trips in the browser before sending, by the contract's rules. Show core's error codes as translated messages.
- Show the screens only to the staff role, and end the session on a `401`. Core still checks the role on every request.
- Add `en` and `pt` translations, styles and Vitest tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `network-management`: adds the staff screens for stops, lines, schedules and trip capacity (FR-NET-01 to FR-NET-05, FR-OCC-01, FR-ACC-04).

## Impact

- **Owning component**: `web` owns the requirements added here: `web/src/api/coreAdmin.ts`, `web/src/staff/`, `web/src/App.tsx`, `web/src/router.tsx`, `web/src/i18n/` and `web/src/styles.css`. Core owns FR-NET and serves the data.
- **Contracts**: consumes `contracts/openapi/core-v1.yaml`, with no contract change:
  - `GET`/`POST /api/v1/admin/stops`, `PATCH /api/v1/admin/stops/{stop_id}`, `POST .../deactivation`;
  - the same four operations for `/api/v1/admin/lines`;
  - `GET`/`POST /api/v1/admin/schedules`, `GET /api/v1/admin/schedules/{schedule_id}`, `POST .../publication`, `POST .../withdrawal`;
  - `PUT /api/v1/admin/trips/{trip_id}/capacity` and `GET /api/v1/trips`.
  Core implements all of them on `main`.
- **Other components**: none. There is no event, migration or new communication path. `web/nginx.conf` already proxies `/api/core/`.
- **Tests**: Vitest unit tests (`web/src/api/coreAdmin.test.ts`) and component tests (`web/src/staff/*.test.tsx`) against contract-shaped fetch doubles. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
