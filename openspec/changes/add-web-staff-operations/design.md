# Design

## Context

`add-web-network-administration` added the staff area (`web/src/staff/`). It has role gating, a staff write hook, and screens for stops, lines, schedules and trip capacity. That change's TD-001 to TD-005 still hold: one staff area, core as the authority on the role, 10 s writes without automatic retry, browser-side rules, and contract local times.

This change adds the rest of #61. It uses two backends:
- **Core** serves the staff disruption operations under `/api/v1/admin/disruptions` (#116).
- **Ticketing** serves:
  - the staff ticket type writes;
  - the staff validation history (`GET /api/v1/admin/validations`, #131);
  - the staff occupancy history (`GET /api/v1/admin/trips/{trip_id}/occupancy`).

  Three Ticketing reads are in `ticketing-v1.yaml` with `x-implemented: false`:
  - the staff ticket type list (#90);
  - the staff ticket search and lookup (#125).

  Each Ticketing staff operation checks the token and the `staff` role itself, and answers `401` or `403 FORBIDDEN`.

See `proposal.md` for the motivation.

## Goals / Non-Goals

**Goals:**
- Staff manage disruptions and ticket types, and consult tickets, validation activity, occupancy and past activity, from the browser.
- The screens that use a planned read work as soon as Ticketing serves it, with no Web release.

**Non-Goals:**
- The audit trail of staff changes (FR-HIS-03). Core serves it since #137, which merged after this change was planned; its staff screen is a separate change.
- Filtering past activity by stop. `GET /api/v1/trips` has no `stop_id` filter yet (FEAT-CORE-08).
- Cancelling or refunding a ticket. The contract has no such operation.
- Changing a disruption's type or scope. The contract allows a withdrawal plus a new registration instead.

## Decisions

### TD-001: One admin client per backend, both under the staff area's authority rule

`TicketingAdminClient` (`web/src/api/ticketingAdmin.ts`) sits next to `CoreAdminClient`, which gains the disruption operations and a ranged trip read. The staff context carries both clients. A `401` or `403` from either backend is handled as slice 1 does it (TD-001 of `add-web-network-administration`):
- `401` ends the session;
- `403` shows the access notice.

Serves FR-ACC-04 and NFR-SEC-01.

- Rejected: one client for both backends. Each backend has its own base URL and contract, as `TicketingClient` and `CoreNetworkClient` already do for passengers.

### TD-002: Keyed creates may be sent again; the key lives as long as the draft

Disruption registration takes an optional `Idempotency-Key`, and ticket type creation a required one. A repeat with the same key and body returns the first result and writes nothing. The form keeps one key per draft:
- The key is made when the form is first sent.
- It is kept while the input is unchanged.
- It is replaced after a success or any change to the input.

So an unconfirmed create (timeout, lost response, `503`) reloads the list and offers "Send again" with the same key, unlike slice 1's creates. An `IDEMPOTENCY_CONFLICT` shows its message; it can only come from a key reused with another body, which the form prevents.

The other writes follow slice 1's TD-002:
- A disruption update and a ticket type revision (`PUT`) send the same values again, so they are safe to resend.
- A repeated resolution or withdrawal answers `422 DISRUPTION_CLOSED`. The screen then reloads the disruption, which shows its final status.

Serves NFR-COM-05, NFR-COM-06 and FR-DIS-01.

- Rejected: a new key per click. A resend after a lost response would register the disruption twice.
- Rejected: keeping a key after the input changes. Ticketing and core would answer `409 IDEMPOTENCY_CONFLICT`.

### TD-003: A planned read that is not served shows "not available yet"

Ticketing answers every route it serves with the contract's error envelope. A route that does not exist yet answers:
- `404` without that envelope;
- or `405`, when another method of the path is served, as for `POST /api/v1/admin/ticket-types`.

`BackendClient` reads such an answer as code `HTTP_ERROR`. So a `404` or `405` with code `HTTP_ERROR` means "not served yet", and the screen says the feature is not available yet. Other cases:
- A `404 NOT_FOUND` with the envelope means the ticket does not exist.
- The ticket type screen falls back to the public catalogue, which lists active types only. It says that inactive types cannot be listed yet.
- The ticket screen hides its lookup until the search answers, so a missing route is never shown as "no such ticket".

Serves FR-TKT-10, FR-TKT-01 and NFR-AVL-03.

- Rejected: waiting for #90 and #125 before building the screens. Web would block on Ticketing again.
- Rejected: a feature flag in `.env`. It would need a Web release when Ticketing ships, and could disagree with what is deployed.

### TD-004: Lisbon times typed by staff become UTC instants through `Intl`

Disruption windows are typed as a Lisbon date and time (`datetime-local`), and sent as UTC instants. Periods are typed as Lisbon dates, from the first day to the last, inclusive. They are sent as `[first day 00:00, day after the last 00:00)` in Lisbon, converted to UTC.

`lisbonLocalToUtc` in `web/src/format/time.ts`:
- guesses the instant;
- reads the guess back through `Intl` in `Europe/Lisbon`;
- corrects it by the difference.

No offset is written by hand. A wall time that does not exist (`01:30` on the spring-forward day) is rejected before sending. A wall time that happens twice (`01:30` on the fall-back day) takes the first occurrence.

Serves NFR-DAT-03.

- Rejected: sending the local time with a fixed `+00:00` or `+01:00`. Half the year would be an hour off.
- Rejected: a time zone library. `Intl` already carries the zone rules, and slice 1 uses it.

### TD-005: The disruption form shapes the scope by type and checks it before sending

The form asks only for the scope its type allows (`DisruptionInput` in `core-v1.yaml`):
- **delay:** one trip, picked by line and service day; the stop it applies from; the minutes.
- **cancellation:** either active lines, or trips picked by line and service day; never both.
- **diversion:** active lines, the stops not served from those lines, and an optional active alternative for each.

Before sending, it checks:
- a description of 1 to 2000 characters;
- a start;
- an end after the start;
- the scope for the type;
- delay minutes of at least 1.

"Preview" sends the same body to `POST /api/v1/admin/disruptions/preview`, which has no side effects, and shows how many lines, stops and trips it would affect. Core still answers `400 VALIDATION_ERROR` or `422 INVALID_DISRUPTION_SCOPE`, and the screen shows the translated message.

Serves FR-DIS-01 and FR-DIS-02.

- Rejected: a free list of ids. Staff would type UUIDs.

### TD-006: Past activity combines the owners' reads, each section on its own

As decided on #124, the past activity screen combines per-resource reads for a Lisbon date range of at most 31 days and an optional line:
- **Trips:** `GET /api/v1/trips` with `service_day_from`, `service_day_to` and `line_id`, counted by status. It reads at most 5 pages of 500. If more remain, it says the counts cover the first 2500 trips.
- **Disruptions:** `GET /api/v1/admin/disruptions` with `from`, `until` and `line_id`, first page. It says so when there are more.
- **Validations:** `GET /api/v1/admin/validations` with `from`, `until` and `line_id`, `limit=1`. The totals cover every match, independent of the page.

Each section loads and fails on its own. A Ticketing outage leaves the trips and disruptions shown (invariant 7).

Serves FR-HIS-02, NFR-AVL-03 and NFR-COM-05.

- Rejected: one combined endpoint. #124 chose per-resource reads, and no contract has one.
- Rejected: an unbounded range. Trips are read page by page, so a year of trips would take many requests.

### TD-007: Paged lists load more with the cursor of the same query

The disruption list, ticket search and validation list show their first page and a "Load more" button while `next_cursor` is set. The button sends the cursor with the same filters and limit. Changing a filter starts again from the first page. Ticketing answers `400 INVALID_INPUT` to a cursor sent with other filters, so a cursor is never reused across queries.

Serves FR-DIS-02, FR-TKT-10 and FR-VAL-09.

- Rejected: reading every page up front. The history only grows.

### Interactions across components

| Interaction | Mode, and why | Contract | Timeout / retries | Dependency down | Duplicates | Consistency |
|-------------|---------------|----------|-------------------|-----------------|------------|-------------|
| web -> core: staff disruption reads, trip reads | sync: staff need the data to act | `contracts/openapi/core-v1.yaml` | 200 ms, one retry after 50 ms | error with correlation id and a manual retry; other screens and sections keep working | reads are safe to repeat | none needed |
| web -> core: disruption writes and preview | sync: staff need the result to continue (NFR-COM-04) | `contracts/openapi/core-v1.yaml` | 10 s, no automatic retry | "not confirmed", reload, manual resend (TD-002) | registration keyed per draft; update repeats the same values; resolve and withdraw answer `DISRUPTION_CLOSED` on repeat | core's single transaction per request |
| web -> ticketing: staff reads | sync: staff need the data to act | `contracts/openapi/ticketing-v1.yaml` | 200 ms, one retry after 50 ms | error with correlation id and a manual retry; "not available yet" for a planned read (TD-003) | reads are safe to repeat | none needed |
| web -> ticketing: ticket type writes | sync: staff need the result to continue | `contracts/openapi/ticketing-v1.yaml` | 10 s, no automatic retry | "not confirmed", reload, manual resend (TD-002) | creation keyed per draft; `PUT` repeats the same revision terms | Ticketing's single transaction per request |

### Data

Web stores no new data. An idempotency key lives only in the open form's state.

## Risks / Trade-offs

- **Ticketing ships #90 or #125 with a different shape.** The screens follow the contract on `main`. A change to it needs Web's review (invariant 12), and the component tests are written from the contract's examples.
- **A `404` with an envelope from a proxy hides "not available yet".** nginx answers without the envelope, so its `404` and `405` read as `HTTP_ERROR`. A route that is served always uses the envelope.
- **A ticket type revision with stale terms overwrites another staff member's change.** The contract's `PUT` has no version check. The form starts from the list as loaded, and the list reloads after every write.
- **Past activity on a busy line hits the page cap.** The screen says the counts cover the first 2500 trips.

## Migration Plan

None: this is a web-only release. Rolling back redeploys the previous web image. The staff menu then lists only slice 1's screens.

## Open Questions

None.
