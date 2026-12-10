# Design: Staff Audit Trail Screen

## Context

Core serves the audit trail at `GET /api/v1/admin/audit-entries` (#137, `add-history-and-audit` TD-007):

- staff only;
- newest first, in cursor pages of 1 to 500 entries;
- optional `from`, `until`, `entity_type`, `entity_id` and `actor_account_id` filters;
- each entry carries the response body of the change as `snapshot`, and the actor as an account id, or null once anonymised.

The staff area from #61 (`add-web-staff-operations`) already has what the screen needs:

- the access handling of its TD-001: a `401` ends the session, a `403` shows the access notice;
- the paging of its TD-007 (`useStaffPages`, `LoadMore`);
- the Lisbon day bounds of its TD-004 (`lisbonDayRange`, `periodRule`);
- the read errors (`StaffReadError`).

The Validations screen combines all of these, and this screen follows it.

## Goals / Non-Goals

**Goals**

- Staff can read, page and filter the audit trail in the web app (FR-HIS-03).
- An anonymised actor reads as such (NFR-SEC-06).

**Non-Goals**

- Showing names or emails of staff accounts. Core never returns them, and there is no staff list to look them up.
- A diff between consecutive snapshots.
- Linking every item. Stops, lines and trips have no staff detail page.
- Changes outside core. Ticket types live in ticketing, which keeps no audit trail.

## Decisions

### TD-001: One paged list with its filters, like the Validations screen

Implements: FR-HIS-03, FR-HIS-02, NFR-COM-05

`AuditPage` keeps its form apart from the filter it applied. Applying sets a new filter, and `useStaffPages` then reads its first page again. **Load more** sends the cursor with that same filter, so a page never mixes two queries.

Defaults:

- **Page size 50.** About one phone screen of reading per page, and well under core's 500.
- **Period: the last seven Lisbon days, today included**, the same as Past activity. A first page of recent changes is the usual question ("what changed this week?").

There is no upper limit on the period. Core pages the trail, so a long period only means more pages. Both dates empty read the whole trail. One date alone is a rule error, because a half-open period is easy to set by mistake.

Alternatives:

- **No default period.** Rejected. The first screen would mix years of changes, and the issue asks for a period filter first.
- **The 31-day cap of Past activity.** Rejected. That cap exists because Past activity counts every trip of the period, and here paging already bounds the work.

### TD-002: Lisbon dates are sent as UTC bounds

Implements: NFR-DAT-03

The period is converted with `lisbonDayRange`: Lisbon midnight of the first day, inclusive, to Lisbon midnight of the day after the last, exclusive. These are the same bounds as Validations and Past activity, so a day with a clock change lasts 23 or 25 hours. Times are shown with `formatLisbonDateTime`.

Alternative:

- **Send Lisbon dates and let core convert.** Rejected. The contract's `from` and `until` are UTC instants, and core has no Lisbon-date parameter.

### TD-003: Each change is one translated phrase per item and action

Implements: FR-HIS-03, NFR-USA-04

The contract allows 14 item and action pairs, for example `schedule` with `created`, `published` or `withdrawn`. Each pair has its own key, for example `staff.audit.change.schedule.published` ("Schedule published", "Horário publicado").

Joining an item word and an action word does not work in Portuguese, because the participle agrees with the noun: "Paragem criada" but "Horário criado". A pair outside the contract still shows the item and the raw action, and a type outside the contract shows the raw type, for example `account (created)` once #156 adds staff accounts. The line is never empty or "undefined". Proper labels for a new type come with the contract change that adds it (#157).

Alternative:

- **Item plus action words.** Rejected, for the agreement above. #150 made the same choice for its sentences.

### TD-004: The item is named from its snapshot, and the snapshot is shown in full

Implements: FR-HIS-03

The snapshot is the item as it was after the change, so it names the item even after a later rename or deactivation:

- a stop or a schedule by its name;
- a line by code and name;
- a trip by its service day;
- a disruption by its type and description.

Disruptions and schedules link to their staff page.

The full snapshot is shown as formatted JSON inside a collapsed **Saved result**. It is a focusable, scrollable block, so keyboard users can scroll it.

Alternatives:

- **Look up current names from the network reads.** Rejected. It shows today's name for yesterday's change, and needs reads the snapshot already makes unnecessary.
- **A field-by-field view per item type.** Rejected for now. Five layouts to maintain, for a screen used to answer "who did this, and when".

### TD-005: The actor is an account id, marked for the signed-in account

Implements: NFR-SEC-06, FR-HIS-03

Core returns only the account id (NFR-SEC-06), and the screen shows it as such:

- **The signed-in staff member's own entries** are marked "(you)". The token's `sub` claim identifies them.
- **A null actor** shows "Anonymised account".
- **Only my changes** fills the account filter with the same `sub`.
- **Ids typed by staff** are trimmed and lower-cased, and must be UUIDs before anything is sent. Core would answer `400 VALIDATION_ERROR` otherwise.

Alternative:

- **Show the email of the signed-in staff member.** Rejected. It would show a personal datum for one actor and an id for all the others.

### TD-006: Access and failures reuse the staff area's handling

Implements: FR-ACC-04, NFR-SEC-01, NFR-COM-05, NFR-AVL-03

The screen lives inside `StaffArea`, so visitors and passengers get the access notice before any read is sent.

The read goes through `useStaffPages`:

- a `401` ends the session;
- a `403` shows the access notice;
- a `503` or a timeout, after the client's single retry of a read, shows `StaffReadError` with the correlation id and a retry.

A failed **Load more** keeps the entries already shown.

Alternative:

- **Own paging and error handling for this screen.** Rejected. The other staff lists already share these, and a second copy could drift on `401` and `403`.

## Risks / Trade-offs

- **[Large snapshots]** → A schedule created with many template trips is a long JSON. It is collapsed by default and scrolls inside a block of at most 20 rem.
- **[Account ids are hard to read]** → Accepted under NFR-SEC-06. A staff directory would be a core change, outside this issue.

## Migration Plan

- No data, contract or deployment change.
- **Rollback:** revert the commit. The screen and its menu entry go, and nothing else depends on them.
