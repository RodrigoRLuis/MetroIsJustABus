# Proposal

## Why

Issue #61 (FEAT-WEB-06) asks for the staff screens that run day-to-day operations. `add-web-network-administration` built the first part: stops, lines, schedules and trip capacity. This change builds the rest of #61:
- disruptions;
- ticket types and ticket information;
- validation activity;
- occupancy, current and historical;
- past activity over a date range.

Every operation these screens use is in `contracts/` on `main`:
- Core serves the staff disruption list and its writes (#116, which also delivers #123).
- Ticketing serves the staff validation history (#131), staff occupancy history, and ticket type creation and editing.

Three Ticketing reads are in the contract but marked `x-implemented: false`:
- the staff ticket type list, including inactive types (#90);
- the staff ticket search;
- the staff ticket lookup (#125).

The screens are built against the contract now. They say "not available yet" until Ticketing serves those reads, so Web does not wait on them. Past activity combines per-resource reads, as decided on #124. The audit trail of staff changes (FR-HIS-03) stays out of scope: core serves it since #137 (`GET /api/v1/admin/audit-entries`), after this change was planned, and its staff screen is a separate change.

Requirements: FR-DIS-01 (Must), FR-DIS-02 (Must), FR-TKT-01 (Must), FR-TKT-09 (Should), FR-TKT-10 (Should), FR-VAL-09 (Must), FR-OCC-04 (Must), FR-HIS-02 (Should), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-AVL-03 (Should), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Extend `CoreAdminClient` (`web/src/api/coreAdmin.ts`) with the staff disruption operations and a ranged trip read. Add `TicketingAdminClient` (`web/src/api/ticketingAdmin.ts`) for the staff ticket type, ticket, validation and occupancy operations. Writes keep slice 1's profile: 10 s and no automatic retry. Disruption registration and ticket type creation send an `Idempotency-Key`, so staff can safely send them again.
- Add six staff screens to the staff area and its menu:
  - **Disruptions:** list in any status, filtered by status and line and paged; register with a preview of the affected lines, stops and trips; show one disruption with its trips; update its description, end or delay minutes; resolve or withdraw it after confirming.
  - **Ticket types:** list including inactive types; create; publish a new revision; deactivate or reactivate.
  - **Tickets:** search by type, owner, state and purchase period, paged; look one up by its id.
  - **Validations:** filter by ticket, ticket type, line, trip, stop and period; accepted and rejected totals; paged list.
  - **Occupancy:** choose a line, day and trip; show current occupancy and the recorded observations.
  - **Past activity:** for a date range and an optional line, the trips by status, the disruptions in the period and the validation totals. Each section loads on its own.
- Convert the times staff type, which are Lisbon local times, to UTC instants through `Intl`. A time that does not exist on the spring-forward day is rejected before sending.
- Show "not available yet" when Ticketing does not serve a planned read. The ticket type screen then falls back to the public catalogue, which lists active types only.
- Add `en` and `pt` translations, styles and Vitest tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `history-audit`: adds the staff screen for past activity over a date range (FR-HIS-02). #137 created this capability with core's history and audit trail.
- `disruptions`: adds the staff screens to list, register, update, resolve and withdraw disruptions (FR-DIS-01, FR-DIS-02).
- `ticketing`: adds the staff screens for ticket types and ticket information (FR-TKT-01, FR-TKT-09, FR-TKT-10).
- `ticket-validation`: adds the staff screen for validation activity (FR-VAL-09).
- `occupancy`: adds the staff screen for current and historical occupancy (FR-OCC-04).

## Impact

- **Owning component**: `web` owns the screens added here:
  - `web/src/api/coreAdmin.ts` and `web/src/api/ticketingAdmin.ts`;
  - `web/src/staff/`, `web/src/format/time.ts`, `web/src/App.tsx` and `web/src/router.tsx`;
  - `web/src/i18n/` and `web/src/styles.css`.

  Core owns FR-DIS, and Ticketing owns FR-TKT, FR-VAL and FR-OCC; they serve the data. FR-HIS-02 is served by each owner for its own data.
- **Contracts**: consumed, with no contract change:
  - `contracts/openapi/core-v1.yaml`: `GET`/`POST /api/v1/admin/disruptions`, `POST .../preview`, `GET`/`PATCH .../{disruption_id}`, `POST .../resolution`, `POST .../withdrawal`, and `GET /api/v1/trips` with a service day range. All are implemented on `main`.
  - `contracts/openapi/ticketing-v1.yaml`, implemented on `main`: `POST /api/v1/admin/ticket-types`, `PUT .../{ticket_type_id}`, `GET /api/v1/admin/validations`, `GET /api/v1/admin/trips/{trip_id}/occupancy`, and the public `GET /api/v1/ticket-types` and `GET /api/v1/trips/{trip_id}/occupancy`.
  - `contracts/openapi/ticketing-v1.yaml`, planned (`x-implemented: false`): `GET /api/v1/admin/ticket-types` (#90), `GET /api/v1/admin/tickets` and `GET /api/v1/admin/tickets/{ticket_id}` (#125).
- **Other components**: none. There is no event, migration or new communication path. `web/nginx.conf` already proxies `/api/core/` and `/api/ticketing/`.
- **Tests**: Vitest unit tests for the clients and the time conversion, and component tests for the screens, against contract-shaped fetch doubles. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
