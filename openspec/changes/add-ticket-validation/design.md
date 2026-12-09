# Design

## Context

Ticketing v1 already describes `POST /api/v1/validations` and `GET /api/v1/admin/validations`. Migration 003 defines the append-only `validations` ledger and enforces a unique key per passenger account. `TicketLifecycle` supplies validity and journey transitions. The #113 worker already projects committed accepted rows. Core's trip snapshot includes served, skipped and alternative stops.

## Goals / Non-Goals

Deliver boarding decisions and paginated staff history through the versioned Ticketing interface. Verify the handoff to occupancy. Capacity enforcement by the occupancy projection, capacity refresh from events and terminal alighting follow #38. This change adds no Web screen or cross-service write.

## Decisions

### TD-001 Passenger validation and trip eligibility

FR-VAL-01, FR-VAL-02, FR-VAL-03, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03. Reuse Ticketing's locally verified passenger role and token subject and its effective lifecycle policy. Use the purchased revision, whose typed terms define validity and permitted journeys; the catalogue's `conditions` field is descriptive free text. This change introduces no free-text rule interpreter. Stored remaining journeys reflect prior accepted decisions. Use a server UTC clock for eligibility and `validated_at` on the response and ledger. Normalize the submitted timestamp for request identity. A passenger-provided time cannot backdate or extend ticket eligibility. Taking the submitted time as authoritative would allow boarding on expired terms and distort history.

Build the served sequence from the current snapshot by replacing skipped stops with their alternatives when provided and omitting the remaining skipped stops. Eligible boarding IDs are those with a later served position in that sequence, consistent with Core's rule that the terminal position is arrival only. A stop ID that also occurs at an earlier served position remains eligible because the request identifies the stop by ID. Reject stops outside this set with 422 `STOP_OUTSIDE_TRIP`. A cancelled or withdrawn trip with an otherwise eligible stop yields a completed rejection with `TRIP_CANCELLED` or `TRIP_WITHDRAWN`. Ticket lifecycle rejections use `TICKET_NOT_YET_VALID`, `TICKET_EXPIRED` or `TICKET_EXHAUSTED`, following lifecycle precedence. Requiring every stop to appear in the original sequence would reject an actual boarding during a diversion. Accepting every original stop would allow validation where the trip does not call.

For scheduled trips, take the UTC `expected_at` of the first and last served stop in sequence, including alternatives at their original sequence and time. The server decision must be at or after the first instant and before the last. Otherwise record `TRIP_OUTSIDE_BOARDING_WINDOW` and preserve the ticket's journeys. Use expected times so delays can extend the window, and compare full instants so trips can cross midnight or a daylight-saving transition. A check based only on ticket validity or the trip's service date would allow boarding on other days or reject the after-midnight portion of the correct trip.

Web submits the request synchronously for an immediate decision through `contracts/openapi/ticketing-v1.yaml`. The client reuses its key on retry, with the project validation budget and bounded retries only for transient failures. Ticketing consumes Core snapshots asynchronously through existing events. On a local trip miss, it uses the synchronous existing Core backfill through `contracts/openapi/core-v1.yaml` and `contracts/schemas/trip-v1.schema.json`, with 250 ms per attempt, two transient retries and 50/100 ms backoff (900 ms request/backoff budget). A definitive trip miss returns 404. Timeout or invalid dependency data returns 503 before the decision. Cached snapshots remain usable, and backfill uses updated_at ordering so it cannot overwrite newer event state. Contacting Core for every validation would make boarding depend on Core availability.

### TD-002 One immutable decision per intent

FR-VAL-04, FR-VAL-05, FR-VAL-06, FR-VAL-07, FR-VAL-08, NFR-REL-01, NFR-REL-03, NFR-DAT-01. Match the stored account/key against the normalized ticket, trip, stop and submitted timestamp before re-evaluating the current ticket or trip. Recheck under transaction concurrency. Scope the ticket row lock to its verified owner. Write the decision and the lifecycle update in the same PostgreSQL transaction, with the account/key uniqueness constraint as the final guard. Attempt the decision insert before consuming a journey. If simultaneous reuse wins that key first, compare the committed decision without changing the losing request's ticket. Bound storage waits and surface 503 on a transient database failure without a durable partial effect. Updating the ticket separately from its decision would leave retries unable to distinguish a committed boarding from a failed response.

Keep the authoritative decision time in the existing column. Add a nullable submitted timestamp column for input identity in a new migration. Existing rows without a submitted timestamp retain the recorded time as their fallback comparison value. Keep accepted and rejected decisions in the append-only operational ledger under FR-HIS-01, with no automatic expiry. Malformed, unauthorized, missing-resource and dependency failures are outside the completed-decision ledger. The existing worker links contributions to committed accepted validation IDs in its own transaction and can retry independently. A new broker event between these two parts of Ticketing would duplicate the ledger and projection machinery.

### TD-003 Staff history authorization and consistent totals

FR-VAL-09, FR-ACC-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-DAT-03, NFR-ARC-04. ADR-012 records the team's acceptance of a read-only exception to invariant 1, scoped to `GET /api/v1/admin/validations` and a locally verified staff token. Staff can filter records across passenger accounts without receiving an owner account identifier. Applying owner scope to this endpoint would make its staff-wide operational history ineffective. An override on passenger endpoints would widen access beyond this use case. The page retains its documented `validations` field. Renaming it to `items` would change the existing v1 schema for naming consistency alone.

Query the ledger and immutable purchased revision in Ticketing's database. Calculate both totals over all matching rows from the same statement snapshot as the page. Return at most the requested limit, 50 by default and 100 at most. Use a descending keyset of decision time and validation UUID. Return an opaque cursor tied to the normalized filters and effective limit, and use one extra row to determine whether there is a next page. A changed query invalidates its cursor. Keep the `validations` response field and add `next_cursor`. Offset pagination could shift existing rows when a validation is appended. Independently querying rows and totals under read committed could produce inconsistent results during boarding. Web reads synchronously with a 200 ms attempt and one retry after 50 ms for transient errors. The service returns 503 on unavailable storage and requires no Core call for history.

## Risks / Trade-offs

- Totals are exact for the current request and may change between pages if new decisions commit. Large date ranges still require counting all matching records. Verify the consultation budget with representative data before deployment.
- The current trip snapshot describes the known disruption state. A newer event can supersede it. Historical validation rows retain the decision made at boarding.

## Migration Plan

Apply the additive nullable column before deploying the new handler. The previous image can read existing tables without the new column. On rollback, redeploy that image and retain the additive schema and committed decisions so a subsequent rollout preserves replay history.
