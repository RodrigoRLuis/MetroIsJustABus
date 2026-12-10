# Proposal

## Why

Since #137 (`add-history-and-audit`), core records one audit entry for each staff change to stops, lines, schedules, trips and disruptions, and serves them to staff at `GET /api/v1/admin/audit-entries`. The web app has no screen for it. Staff can only read the trail with `curl`, so FR-HIS-03 cannot be shown or used.

Issue #145 asks for a read-only audit trail screen in the staff area. #61 left it out because core had no trail when that work was planned.

Requirements: FR-HIS-03 (Should), FR-HIS-02 (Should), FR-ACC-04 (Must), NFR-SEC-01 (Must), NFR-SEC-06 (Must), NFR-DAT-03 (Must), NFR-COM-05 (Must), NFR-AVL-03 (Should), NFR-USA-03 (Should), NFR-USA-04 (Could)

## What Changes

- Add an **Audit trail** screen at `/staff/audit`, listed in the staff menu.
- List core's audit entries newest first, 50 per page, with **Load more**.
- Filters:
  - a period of Lisbon dates, sent as UTC bounds, the last seven days by default; both dates empty read the whole trail;
  - the item type;
  - the item id;
  - the staff account id, with an **Only my changes** button that fills in the signed-in account.
- Each entry shows:
  - its time in Lisbon;
  - the change as one translated phrase, for example "Schedule published";
  - a short name of the item, read from the snapshot, linked to the item's staff page for disruptions and schedules;
  - the acting account id, marked "(you)" for the signed-in account, or "Anonymised account";
  - the item id and correlation id;
  - the full snapshot, folded under **Saved result**.
- Check ids and the period before sending. A `401` ends the session, a `403` shows the access notice, and a `503` or timeout offers a retry.
- Texts in `en.ts` and `pt.ts`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `history-audit`: adds the staff web screen for the audit trail (FR-HIS-03).

## Impact

- **Owning component**: `web` owns the requirement added here: `web/src/staff/AuditPage.tsx`, `web/src/api/coreAdmin.ts`, `web/src/staff/StaffArea.tsx`, `web/src/router.tsx`, `web/src/i18n/` and `web/src/styles.css`. Core serves the data.
- **Contracts**: consumes `listAuditEntries` in `contracts/openapi/core-v1.yaml` and `contracts/schemas/audit-entry-v1.schema.json`. No contract change. `x-consumers: [web]` is already declared.
- **Other components**: none. No event, migration or new path.
- **Tests**: a Vitest component test in `web/src/staff/audit.test.tsx`, with the audit read added to the staff fetch double in `web/src/test/opsFixtures.ts`.
- **Deployment / configuration**: none.
- **Documentation**: none beyond this change.
