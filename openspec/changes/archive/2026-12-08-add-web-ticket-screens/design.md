# Design

## Context

`web` has the application shell, `BackendClient` (consultation profile: 200 ms per attempt, one retry after 50 ms; `POST` never retries), `AuthProvider` with the Core access token in session storage, and the network consultation screens. `/tickets` is a placeholder. `contracts/openapi/ticketing-v1.yaml` specifies, and Ticketing serves, the ticket type list (#34), the purchase (#35, PR #91), the passenger's tickets with the states `issued`, `expired` and `exhausted` (#36, PR #103) and a trip's current occupancy (#38, PR #113). ADR-009 makes payment a local simulation inside Ticketing. PR #91 fixes the purchase client profile: a 4 s per-attempt timeout and no automatic retry. See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Passenger screens for FR-TKT-02 to FR-TKT-06 and FR-TKT-08 against `ticketing-v1.yaml`.
- A purchase that never issues two tickets for one intent, even after a lost response or a reload (FR-TKT-05).
- An occupancy indication for upcoming and ongoing trips (FR-OCC-05).
- Screens that stay usable when Ticketing fails (NFR-AVL-03, Invariant 7).

**Non-Goals:**
- Collecting card or other payment details: payment is simulated (ADR-009).
- Ticket validation screens (#37) and staff screens for ticket types or occupancy (#61).
- Occupancy on every departure of a stop: one read per departure is too many calls for a phone screen.
- End-to-end tests on the deployed system and a full accessibility audit (#62).

## Decisions

### TD-001 — One typed client for the passenger Ticketing operations

Serves: FR-TKT-02, FR-TKT-03, FR-TKT-06, FR-OCC-05, NFR-COM-05

`TicketingClient` (`web/src/api/ticketing.ts`) wraps the Ticketing `BackendClient` with one method per passenger operation and the schema types.

- **Communication**: synchronous REST through the nginx `/api/ticketing/` proxy. The passenger waits on screen for the answer, including the purchase outcome, which ADR-009 makes immediate (NFR-COM-04). Contract: `contracts/openapi/ticketing-v1.yaml`.
- **Reads** (ticket types, own tickets, occupancy): the consultation profile, 200 ms per attempt, one retry after 50 ms, 450 ms worst case. They are idempotent `GET`s, so the retry is safe.
- **Purchase**: 4 s per attempt and no automatic retry, as the contract states. The server's worst case is about 3.2 s (a 2 s connection timeout plus six statements at 200 ms).
- **Tokens**: own tickets and the purchase send the Core access token. The ticket type list and occupancy are public and send none.
- **Dependency down**: each section shows a translated message with the `correlation_id` and a retry action. The rest of the screen keeps working.
- **Consistency**: the purchase is one call to one component, so there is no multi-component operation (NFR-COM-07 does not apply).

Alternatives considered:
- **Reuse `CoreNetworkClient` or the consultation `ErrorNotice`**: rejected. They name core's errors ("this line, stop or trip does not exist"), which would mislead on a ticket screen.

### TD-002 — One purchase intent, one key, kept until the outcome is known

Serves: FR-TKT-03, FR-TKT-04, FR-TKT-05, NFR-COM-06

Choosing "Buy" opens a confirmation that shows the ticket type and its price, and says the payment is simulated. Confirming is the payment step. It creates an intent `{account_id, ticket_type_id, idempotency_key}` with a new random UUID key and saves it in session storage before the call, in an entry of its own account (`metro_pending_purchase:<account_id>`).

| Outcome | Screen | Intent |
|---|---|---|
| `201` | "Ticket purchased", the ticket list reloads | cleared |
| `422 PAYMENT_DECLINED` | "Payment declined, no ticket was issued", with "Try again" | cleared; "Try again" creates a new intent with a new key |
| `422 TICKET_TYPE_UNAVAILABLE`, `404` | "No longer available", the type list reloads | cleared |
| timeout, network failure, `502`, `503`, `504` | "We could not confirm your purchase. Retrying will not charge you twice", with "Retry" only; other purchases are blocked | kept until Ticketing gives one of the definitive answers in this table; "Retry" sends the same key |
| `401` | the session expires and the passenger is asked to sign in | kept, for the same account |
| `400`, `403`, `409`, other | a generic error | cleared |

An unconfirmed intent cannot be dismissed. The request may still commit in Ticketing after the client gave up, and the ticket list cannot prove it did not, so a new key could issue a second ticket. The passenger retries until Ticketing answers; a replayed approval or decline returns the first outcome, so the retry is always safe. After a definitive answer, buying the same type again is a deliberate new purchase with a new key. A saved intent is shown again after a reload, but only to the account that created it. Each account has its own entry, so another passenger signing in on the same tab and buying neither overwrites nor clears it. The key never leaves the browser except as the `Idempotency-Key` header.

Alternatives considered:
- **Automatic retry of the purchase**: rejected. The contract forbids it, and the passenger should decide.
- **Key in component state only**: rejected. A reload after a lost response would start a new intent and could buy a second ticket.
- **Key derived from the account and the type**: rejected. A passenger who buys the same type twice on purpose would get the first ticket back.
- **A "Cancel" that drops an unconfirmed intent**: rejected in the Ticketing owner's review of PR #115. Dropping the key re-enables Buy, and a second key could issue a second ticket if the first request committed.
- **One storage entry for the whole tab**: rejected in the same review. Another account's purchase would overwrite the pending intent, and the first account could not recover it after signing back in.

### TD-003 — Ticket list from the server, named from the catalogue

Serves: FR-TKT-06, FR-TKT-08, NFR-SEC-01, NFR-DAT-03

The signed-in passenger's tickets come from `GET /api/v1/tickets`, newest validity first. Each shows the ticket type name, its state, the remaining journeys, the validity window in Lisbon time and the ticket ID to present at validation. The `Ticket` schema has no name, so names come from the ticket type list. A type that is no longer sold is not in that list, and its tickets say "Ticket type no longer sold". The contract's states `issued`, `expired` and `exhausted` (#36) are translated ("No journeys left" for `exhausted`). A state added later is shown as its code, so it is never hidden. Staff see that buying needs a passenger account, and visitors are asked to sign in. Account scoping stays with Ticketing (Invariant 1): Web only sends the token.

Alternatives considered:
- **Read each ticket's type by ID**: rejected. It costs one call per ticket, and the detail read returns 404 for inactive types anyway.
- **Compute the state on the client from the validity window**: rejected. Ticketing owns the lifecycle (FR-TKT-07).

### TD-004 — Occupancy indication on the trip screen

Serves: FR-OCC-05, NFR-AVL-03, NFR-USA-01

The trip screen reads `GET /api/v1/trips/{trip_id}/occupancy` only for a scheduled trip whose last stop's expected time has not passed (an upcoming or running trip, using the injected clock). It shows a level in words: "Full" when no capacity is left, "Busy" from 70% occupied, otherwise "Seats available", plus the time of the observation. For a trip with no boardings, Ticketing reports the time it captured the trip, which can be days old, so an observation from another Lisbon day also shows its date. Text carries the meaning, not colour (WCAG 2.1 AA 1.4.1). `404` (a trip Ticketing does not know) says no occupancy information is available. Other failures show a short notice with a retry, and the trip's times stay shown (Invariant 7). A first read of a trip can exceed the 200 ms budget while Ticketing fetches it from Core. Web keeps its one automatic retry and then shows the notice. Ticketing keeps the fetched trip, so the passenger's retry is a cached read (confirmed on PR #113).

Alternatives considered:
- **Exact counts**: rejected for passengers. A level is easier to read on a phone, and exact counts are a staff view (FR-OCC-04).
- **Occupancy on each departure of a stop**: rejected (see Non-Goals).

## Risks / Trade-offs

- [Screens are tested against contract-shaped doubles, not the running services] → #91, #103 and #113 implement the contract, and the doubles follow its schemas. Verification on the deployed system is deferred to #62.
- [A ticket type renamed after purchase shows its current name] → The `Ticket` schema carries no name. Adding one is a contract change for Ticketing to decide.
- [An unconfirmed purchase blocks new purchases until Ticketing answers] → Buying needs Ticketing anyway, and every retry reaches a definitive answer once Ticketing is back, so the block cannot outlast an outage.
- [Session storage is per tab] → A purchase interrupted in one tab is not offered in another. The server still replays the first outcome if the same key is used, and a new tab cannot reuse a key it never had.

## Migration Plan

No data or deployment change. Rollback is redeploying the previous `web` image.
