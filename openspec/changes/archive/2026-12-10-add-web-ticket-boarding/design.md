# Design: Board a Trip with a Ticket

## Context

Ticketing decides boardings at `POST /api/v1/validations` (`add-ticket-validation`). The request is passenger-authenticated and idempotent by key. It answers:

- **`200`** with `accepted`, or with `rejected` and a reason;
- **`422 STOP_OUTSIDE_TRIP`** when the trip doesn't pick up at that stop;
- **`503`** when it cannot decide, for example when a trip it is missing cannot be fetched from core.

The boarding window runs from the first served stop's expected instant, inclusive, to the last one's, exclusive. A stop can be boarded when it is served, directly or as a diversion's alternative, and has another served stop after it.

The web app already shows the passenger's tickets, and buys them with a saved intent and a retry that reuses the same key (`add-web-ticket-screens` TD-002). Core's public reads give lines, stops and trips with expected times.

## Goals / Non-Goals

**Goals**

- A passenger can board a running trip with a usable ticket and see the journey used (FR-VAL-01, FR-VAL-05).
- No retry ever uses two journeys (FR-VAL-06).
- Every rejection reads as a sentence (FR-VAL-03).

**Non-Goals**

- A real validator, QR codes or NFC. The ticket id is already shown for that later (FR-TKT-08).
- Choosing the trip from a stop or from a map.
- Showing occupancy after boarding. The trip screen shows it, and ticketing updates it on its own path (FR-OCC-02).

## Decisions

### TD-001: The simulated validator picks a line, a trip running now and a stop

Implements: FR-VAL-01, NFR-DAT-03

**Board** opens a panel inside the ticket, with three steps:

1. **The line.**
2. **The trip.** Web reads the line's trips of yesterday's and today's Lisbon service days, so a trip past midnight is offered. Yesterday is counted back from noon UTC of today, so a 23- or 25-hour clock-change day never skips or repeats a date, and the window is compared on `expected_at` instants, never on local times. It keeps the scheduled ones whose boarding window contains now, measured with the injected clock and the same window as ticketing. They are labelled by departure time, first stop and last stop.
3. **The stop.** The offered stops are ticketing's boarding stops: served or alternative stops with another served stop after them, each offered once. The next stop expected at or after now is preselected, the stop where a passenger at the door most likely is.

A ticket gets **Board** when it is `issued` with journeys left. Its validity window is not checked in the browser. Ticketing decides that, and answers `TICKET_NOT_YET_VALID` or `TICKET_EXPIRED` in words.

Alternatives:

- **Type or paste a trip id.** Rejected. It's unusable for a passenger, and the issue asks for a choice.
- **Offer every trip of the day.** Rejected. Most would be refused with `TRIP_OUTSIDE_BOARDING_WINDOW`.
- **Hide tickets outside their validity window.** Rejected. It duplicates ticketing's rule with the browser's clock.

### TD-002: One attempt keeps its key and body until a definitive answer

Implements: FR-VAL-06, NFR-COM-05, NFR-COM-06

Pressing **Validate** creates an attempt:

- a new Idempotency-Key;
- the chosen ids;
- `validated_at`, from the injected clock, in UTC without fraction.

The attempt is saved per account in session storage before sending, as purchase intents are. Ticketing treats `validated_at` as part of the request's identity, so a retry must resend the very same body. Rebuilding it would get `409 IDEMPOTENCY_CONFLICT`.

The request is sent once, with a **2 s** timeout. The `openspec/config.yaml` row "validation decision 250 ms, 2 (50, 100 ms), 900 ms" is ticketing's own budget for deciding, including its core fetch, and NFR-PRF-02 targets 1 s. The web call waits above that budget, so a slow but successful decision is not cut off and turned into an unconfirmed boarding. The shared client never retries a POST.

| Answer | Outcome | Attempt |
|---|---|---|
| `200` accepted or rejected | decided; the ticket list is read again | cleared |
| `422 STOP_OUTSIDE_TRIP`, `404`, other `4xx` | failed, with **Choose again** | cleared |
| `503` with any code, a timeout, a network failure | unconfirmed: **Try again** resends the same attempt, and other Board buttons are disabled | kept |
| `401` | the session ends | kept for the same account |

A reload finds the saved attempt and shows it as unconfirmed. Any `503` counts as unconfirmed, whatever its code, because the contract leaves the code of a failed trip fetch open.

Alternatives:

- **Retry automatically.** Rejected. As with purchases, only the passenger decides to send again, and they see why.
- **Keep the attempt in memory only.** Rejected. A reload after a lost answer would send a new key and could use a second journey.
- **Time out at ticketing's 900 ms or NFR-PRF-02's 1 s.** Rejected. Network time comes on top of ticketing's budget, so decisions made in time would often show as unconfirmed.

### TD-003: One sentence per reason, and each says whether a journey was used

Implements: FR-VAL-03, NFR-USA-04

Each reason code of the contract has its own sentence in `en` and `pt`, for example "Boarding refused: this trip is cancelled. No journey was used." An unknown code shows "Boarding refused (CODE)". Every failure sentence states that no journey was used, which is the passenger's real question at the door.

## Risks / Trade-offs

- **[Trip read size]** → Two service days of one line fit in one page of 500 trips, and the client caps reading at five pages.
- **[Clock skew]** → The browser clock only picks which trips to offer. Ticketing decides with its own clock, and a skewed browser gets a translated `TRIP_OUTSIDE_BOARDING_WINDOW`.
- **[A boarding is pending when the passenger signs out]** → The attempt stays for that account in this tab's session storage only, and no other account ever sees it.

## Migration Plan

- No data, contract or deployment change.
- **Rollback:** revert the commit. Board disappears, and saved attempts are only read by this code.
