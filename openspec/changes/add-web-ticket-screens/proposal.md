# Proposal

## Why

Issue #59 (FEAT-WEB-04) asks for the passenger ticket screens: the ticket types with their prices and conditions, buying a ticket with the payment step and safe retries, the passenger's own tickets with state, remaining journeys and validity window, and an occupancy indication for upcoming and ongoing trips. The `/tickets` screen is a placeholder today. Ticketing specifies and serves every operation these screens need in `contracts/openapi/ticketing-v1.yaml`. Payment is simulated by Ticketing (ADR-009), so Web collects no payment details.

Requirements: FR-TKT-02 (Must), FR-TKT-03 (Must), FR-TKT-04 (Must), FR-TKT-05 (Must), FR-TKT-06 (Must), FR-TKT-07 (Must), FR-TKT-08 (Must), FR-OCC-05 (Should), NFR-SEC-01 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-AVL-03 (Should), NFR-DAT-03 (Must), NFR-USA-01 (Must), NFR-USA-04 (Could), NFR-TST-01 (Must), NFR-TST-05 (Must), NFR-TST-06 (Must), NFR-TST-07 (Must), NFR-TST-09 (Must)

## What Changes

- Add a typed `TicketingClient` (`web/src/api/ticketing.ts`) for the passenger operations of `ticketing-v1.yaml`: list ticket types, purchase a ticket, list own tickets and read a trip's occupancy.
- Replace the `/tickets` placeholder with the ticket types (name, price, validity, journeys, conditions), a confirmation step that shows the amount before a simulated payment, and the signed-in passenger's tickets with the ticket ID to present at validation.
- Send each purchase intent once with a fresh `Idempotency-Key`, keep the key in session storage, per account, until Ticketing gives a definitive outcome, and offer a manual retry with the same key after a timeout, lost response or `503`. A declined payment offers a new attempt with a new key.
- Show an occupancy indication on the trip screen for trips that are upcoming or running.
- Add `en`/`pt` translations, styles and Vitest tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `occupancy`: adds the passenger occupancy indication for upcoming and ongoing trips (FR-OCC-05).
- `ticketing`: adds the passenger screens for consulting ticket types, buying a ticket and consulting own tickets (FR-TKT-02 to FR-TKT-06, FR-TKT-08).

## Impact

- **Owning component**: `web` owns the requirements added here (`web/src/api/`, `web/src/tickets/`, `web/src/auth/AuthContext.tsx`, `web/src/consultation/TripPage.tsx`, `web/src/consultation/TripOccupancy.tsx`, `web/src/consultation/shared.tsx`, `web/src/App.tsx`, `web/src/i18n/`, `web/src/styles.css`). FR-TKT and FR-OCC belong to ticketing, which serves the data.
- **Contracts**: consumes `contracts/openapi/ticketing-v1.yaml` (`GET /api/v1/ticket-types`, `POST /api/v1/purchases`, `GET /api/v1/tickets`, `GET /api/v1/trips/{trip_id}/occupancy`). No contract change. Ticketing serves all four: ticket types (#34), the purchase (#35, PR #91), ticket listing (#36, PR #103) and occupancy (#38, PR #113).
- **Other components**: none. No event, migration or new communication path. `web/nginx.conf` already proxies `/api/ticketing/`.
- **Tests**: Vitest unit tests (`web/src/api/ticketing.test.ts`) and component tests (`web/src/tickets/tickets.test.tsx`, `web/src/consultation/occupancy.test.tsx`) against contract-shaped fetch doubles. End-to-end tests on the deployed system belong to #62.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
