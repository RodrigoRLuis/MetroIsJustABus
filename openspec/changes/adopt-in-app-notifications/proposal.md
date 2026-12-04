# Proposal

## Why

The team decided in issue #73 that notifications are delivered in-app only for the final delivery. The
decision is not recorded anywhere in the repository yet, and requirements.md still assumes several channels
and passenger contact data (FR-ACC-03, FR-SUB-03, FR-NOT-02, FR-NOT-03). The notification features (#41,
#44, #45) and the accounts feature (#49) are about to be specified against these requirements, so the
requirements and the project context must reflect the decision first. Otherwise those changes would model
contact data and channel preferences that nobody will build.

Requirements: FR-ACC-03 (Must), FR-SUB-03 (Must), FR-NOT-02 (Must), FR-NOT-03 (Must), NFR-SEC-06 (Must),
NFR-COM-04 (Must), NFR-MNT-02 (Must)

The four FR IDs are reworded here, not implemented. Their behaviour is implemented and tested by the features
listed under Impact.

## What Changes

- Add ADR-006 "In-app notifications only": notification stores each notification per account in its own
  database and web shows it by polling notification's API. There is no email, push or SMS. Notifications
  are addressed by account id (`sub` claim, ADR-005), so notification needs no passenger contact data and
  core events carry none. Web polling keeps the feature working without WebSockets (invariant 8). Delivery
  into the in-app store must still meet NFR-PRF-03. On `core.account.deleted`, notification deletes the
  account's subscriptions and notifications. Any further channel needs a new ADR.
- Propose these edits to requirements.md for team approval (IDs and priorities unchanged):

  | ID | Current text | Proposed text |
  |---|---|---|
  | FR-ACC-03 | Passengers shall be able to manage their profile and the contact data used for notifications. | Passengers shall be able to manage their profile. |
  | FR-SUB-03 | Passengers shall be able to set notification preferences: enabled channels and types of events of interest. | Passengers shall be able to set notification preferences: the types of events of interest. |
  | FR-NOT-02 | Notifications shall be delivered through the channels chosen in the passenger's preferences. | Notifications shall be delivered in-app: stored for the passenger's account and shown in the web app. |
  | FR-NOT-03 | A passenger shall receive at most one notification per relevant change and channel, even when events or deliveries are retried or duplicated. | A passenger shall receive at most one notification per relevant change, even when events or deliveries are retried or duplicated. |

- Update the open decisions in `openspec/config.yaml`: notification channels are no longer open, and the
  contact-data part of the notification-data question is resolved. How notification learns the line, stop
  and trip relations needed for indirect matching (FR-NOT-01) stays open.
- No code, contract, migration or deployment change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. No existing spec in `openspec/specs/` covers accounts, subscriptions or notifications, and this
change adds no behaviour. The change sets `skip_specs: true`. The `accounts`, `subscriptions` and
`notifications` capabilities are specified by the feature changes that implement them, using the reworded
requirements.

## Impact

- **notification** (owner of the decision, and of subscriptions, preferences, delivery and history): no code
  change. #41 drops channel preferences, #44 delivers into the in-app store and no longer has to choose
  channels, and #45 is the API that web polls. The notification owner must approve ADR-006.
- **core** (owner of FR-ACC): no code change. `accounts` gets no contact columns, so TD-010 of
  `add-core-schema-and-contracts` stays valid. `core.account.deleted` already carries only `account_id`.
  The core owner must approve ADR-006.
- **web**: no code change now. #60 shows notifications by polling notification's API.
- **ticketing**: not affected.
- **contracts/**: unchanged. `contracts/openapi/notification-v1.yaml` gains the notification endpoints in
  #41 and #45, with no channel fields.
- **Events**: unchanged. `core.account.deleted` is consumed by notification for cleanup.
- **Migrations, deployment configuration, tests**: none. Acceptance tests for the reworded FRs come with
  their implementing features.
- **Documents**: `docs/adr/006-in-app-notifications-only.md` (new), `requirements.md` (four rows),
  `openspec/config.yaml` (open decisions).
- **Outside this change**: the text of issues #41, #44 and #49 has to be updated, and #73 closed when this
  change merges.
