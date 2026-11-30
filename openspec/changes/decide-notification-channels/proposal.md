# Proposal

## Why

Notification channels and passenger contact data are open decisions in the project context, and they block the
notification features (FEAT-NOT-02, -04, -05, issues #41, #43, #44) and core's account model (TD-010 in
`add-core-schema-and-contracts`). Issue #73 records the team's decision: for the final delivery, notification
delivers in-app only. This change writes that decision down as ADR-005 and proposes the requirement edits it
implies, so that requirements, ADRs and the coming feature specs agree before anyone builds a channel.

Requirements: NFR-ARC-05 (Must), NFR-SEC-06 (Must), NFR-MNT-02 (Must), NFR-MNT-03 (Must)

Requirements proposed for rewording (team approval needed, no new IDs): FR-ACC-03 (Must), FR-SUB-03 (Must),
FR-NOT-02 (Must).

## What Changes

- Add ADR-005 "In-app notifications only" in `docs/adr/`, status Proposed until the notification owner writes it
  off and the core owner approves. Decision: notifications are stored per account in notification's database and
  shown in web; no email, push or SMS; any further channel needs a new ADR.
- Record the consequences the ADR fixes: notification addresses passengers by account id (`sub`, ADR-004) and
  holds no contact data; core events and `accounts` stay free of contact data (TD-010 unchanged); web reads
  notifications by polling, with WebSocket or SSE push only as an optional extra (invariant 8); NFR-PRF-03 is
  measured until the notification is readable through notification's API; on `core.account.deleted`
  notification deletes that account's subscriptions and preferences, so it produces no further notifications
  for it, and keeps the notifications already delivered as history (FR-HIS-01). This deviates from issue #73,
  which also deletes the notifications (design TD-005).
- Propose edits to `requirements.md` for team approval, keeping every ID and priority:
  - FR-ACC-03: drop "the contact data used for notifications".
  - FR-SUB-03: drop "enabled channels"; preferences are the types of events of interest.
  - FR-NOT-02: replace "through the channels chosen in the passenger's preferences" with in-app delivery to the
    passenger's account, shown in the web app.
- After approval, update the project context's open decisions in `openspec/config.yaml` (channels and the
  contact-data part are resolved; the line, stop and trip relations for indirect matching stay open) and propose
  rewrites of the issues built on the old wording: #40, #41, #43, #44, #45, #49, #57, #60 and #73.

No code, contract, event, migration or deployment configuration changes.

## Capabilities

### New Capabilities

None. The in-app delivery behaviour is specified by the notification feature changes (FEAT-NOT-02 to -06) and the
web feature FEAT-WEB-05, which follow ADR-005. The change sets `skip_specs: true`.

### Modified Capabilities

None. `platform-foundation` and `delivery-pipeline` are not affected.

## Impact

- **notification** (owner of subscriptions, preferences, delivery and history; owner of ADR-005): no code change
  now. Its features will store notifications per account, need no contact data, and on
  `core.account.deleted` (already bound to its queue by TD-013) delete the account's subscriptions and
  preferences while keeping its notification history.
- **core** (owner of accounts, FR-ACC): no change. `accounts` keeps no contact columns (TD-010); the core owner
  approves ADR-005.
- **web**: no change now. FEAT-WEB-05 shows notifications by polling notification's API; FEAT-WEB-02 no longer
  needs a contact-data screen if the FR-ACC-03 edit is approved.
- **ticketing**: not affected.
- **contracts/**: none now. `core.account.deleted-v1` already exists; notification's own OpenAPI is written by
  its features.
- **Documents**: `docs/adr/005-in-app-notifications-only.md` (new), `requirements.md` (three reworded rows after
  approval), `openspec/config.yaml` open decisions (after approval), `features.md` unchanged (IDs stay).
- **Issues**: #73 (this decision; its deletion consequence to be corrected); #40, #41, #43, #44, #45, #49, #57 and #60 to be rewritten, proposed to their owners, not
  edited by an agent without confirmation.
- **Tests, migrations, deployment configuration**: none.
