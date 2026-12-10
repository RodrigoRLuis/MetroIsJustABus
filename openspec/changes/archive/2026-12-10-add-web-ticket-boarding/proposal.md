# Proposal

## Why

Since #131 (`add-ticket-validation`), ticketing decides boardings at `POST /api/v1/validations`, called with the passenger's own token. Nothing in the web app calls it. Without it:

- tickets never lose journeys or change state;
- occupancy never moves;
- the staff Validations, Occupancy and Past activity screens have nothing to show without `curl`.

Issue #152 asks for a **Board** action on the passenger's tickets, presented as the simulated validator at the bus door, the way ADR-009 simulates payment.

Requirements: FR-VAL-01 (Must), FR-VAL-03 (Should), FR-VAL-05 (Must), FR-VAL-06 (Must), FR-TKT-06 (Must), FR-TKT-08 (Must), FR-OCC-02 (Must), NFR-COM-05 (Must), NFR-COM-06 (Must), NFR-SEC-01 (Must), NFR-DAT-03 (Must), NFR-USA-04 (Could)

## What Changes

- **Board on a ticket.** In *My tickets*, each issued ticket with journeys left gets **Board**. It opens the simulated validator:
  - choose a line;
  - choose one of its trips running now, read from today's and yesterday's service days;
  - choose the boarding stop, preselected to the next one;
  - press **Validate**.
- **The request.** Web sends `ticket_id`, `trip_id`, `stop_id` and `validated_at` (UTC) with a new `Idempotency-Key` per attempt. The attempt is kept in session storage until ticketing answers definitively.
- **The answer:**
  - **accepted:** a message, and the ticket is read again, so it shows the journey used;
  - **rejected:** one translated sentence per reason code, and the code itself for an unknown one;
  - **`422 STOP_OUTSIDE_TRIP` or `404`:** a message and **Choose again**.
- **No definitive answer** (`503`, a timeout or a network failure): the screen says the boarding may have been recorded, and offers **Try again** with the same key and body. Other boardings wait meanwhile. The same applies after a reload.
- **Session end.** A `401` ends the session and keeps the attempt for the same account.
- **Texts** in `en.ts` and `pt.ts`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ticket-validation`: adds passenger boarding from the web application (FR-VAL-01, FR-VAL-03, FR-VAL-06).

## Impact

- **Owning component**: `web` owns the requirement added here: `web/src/tickets/` (`TicketsPage.tsx`, the new `BoardTicket.tsx` and `boarding.ts`), `web/src/api/ticketing.ts` and `web/src/i18n/`. Ticketing decides, and core serves the trips.
- **Contracts**:
  - consumes `POST /api/v1/validations` (`ValidationInput`, `Validation`) in `contracts/openapi/ticketing-v1.yaml`;
  - consumes `GET /api/v1/lines`, `GET /api/v1/stops` and `GET /api/v1/trips` in `contracts/openapi/core-v1.yaml`.

  No contract change.
- **Other components**: none. No event, migration or new path. Ticketing's occupancy moves through its existing path (FR-OCC-02).
- **Tests**: a Vitest component test in `web/src/tickets/boarding.test.tsx`.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change. The validator is simulated, like payment in ADR-009, and needs no new ADR because no technology or project-wide decision is added.
