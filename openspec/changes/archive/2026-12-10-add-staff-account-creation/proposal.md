# Proposal

## Why

Registration creates only passengers. The only way to get a staff account is `python -m
core.accounts.bootstrap_staff`, which needs shell access to the VM and creates one account per run from environment
variables. So every extra staff account (teammates, graders, the demo) needs someone on the server. A signed-in
staff member should be able to create another staff account through core's API, and see who has staff access. The
web screen is issue #157. This change is issue #156.

No requirement in `requirements.md` asks for staff to create staff accounts. The bootstrap command, the
`First staff account` requirement of `accounts`, is already traced to FR-ACC-04, so this change follows that
precedent and adds no new ID. Whether to add an explicit requirement was decided before the PR was opened: none is
added (see design.md, Open Questions).

Requirements: FR-ACC-02 (Must), FR-ACC-04 (Must), FR-HIS-02 (Should), FR-HIS-03 (Should), NFR-COM-05 (Must),
NFR-COM-06 (Must), NFR-MNT-02 (Must), NFR-SEC-01 (Must), NFR-SEC-06 (Must), NFR-SEC-08 (Must)

## What Changes

- **`POST /api/v1/admin/accounts`, staff only.** It creates an active account with role `staff` from `email`,
  `display_name` and an initial `password`, with the same validation as registration. It answers `201` with the
  account. A taken email, whatever the role of its account, answers `409 EMAIL_ALREADY_REGISTERED` and changes
  nothing. A passenger is never promoted, as with the bootstrap command.
- **`GET /api/v1/admin/accounts?role=staff`, staff only.** It lists the active staff accounts (id, email, display
  name, role, creation instant), oldest first, wrapped in `{"items": [...]}`. `role` is required and only `staff` is
  accepted, so the endpoint never exposes passenger personal data.
- **Audit trail.** Each creation writes one audit entry with `entity_type` `account` and action `created`, in the
  same transaction as the account. Its snapshot holds only the account id, role and creation instant, not the email
  or display name, because audit entries can never be deleted (NFR-SEC-06). Core's database gains `account` in the
  `entity_type` check (a new migration). The audit read accepts `entity_type=account`.
- **Contract first.** `contracts/openapi/core-v1.yaml` gets the two operations and a `StaffAccountCreation` schema,
  and `entity_type` `account` in the audit read filter. `contracts/schemas/audit-entry-v1.schema.json` gets the
  `account` entity type and its snapshot rule. Adding an enum value is additive for the only consumer, web.
- **No password, password hash or token in a log or response**, as for registration. The log line names the new
  account id and the acting staff account id only.
- **Out of scope:**
  - changing one's own password (#158 core, #159 web);
  - promoting, demoting, disabling or deleting staff accounts;
  - listing passengers;
  - the web screen (#157);
  - retiring the bootstrap command, which stays the way to create the first staff account.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `accounts`: adds staff creation of staff accounts and the staff account list.
- `history-audit`: account creation is a recorded staff change, with a snapshot that holds no personal data, and
  `account` becomes a valid `entity_type` filter of the audit read.

## Impact

- **Owning component:** core owns both capabilities (FR-ACC and FR-HIS for its own data).
- **Code (core):** `core/accounts/api.py` (two handlers), `core/accounts/service.py` (staff creation and list,
  with the audit recorder), `core/accounts/repository.py` (list query), `core/audit/model.py` (`ENTITY_TYPES`).
- **Migration:** `core/migrations/014_audit_account_entity.sql` and rollback, replacing
  `audit_entries_entity_type_check`. 013 is taken by `add-rolling-trip-generation` (PR #168). The migration declares
  a dependency on 012 (design.md, TD-006). Additive: the previous release never writes `account`.
- **Contracts:** `contracts/openapi/core-v1.yaml`, `contracts/schemas/audit-entry-v1.schema.json`. No event is added
  or changed, so ticketing and notification are unaffected.
- **Web (consumer, not changed here):** the audit trail screen of PR #161 types `entity_type` as a closed union of
  five values. It must show an `account` entry (label "Staff account created") or fall back gracefully. That is
  coordinated with the owner of #161 or done in #157. The new screen is #157.
- **Tests:** core unit tests (service and handler), core integration tests against a real PostgreSQL (endpoints,
  audit, concurrency, migration), contract tests in `tests/test_contracts.py`.
- **Documents:** the root `README.md`, which describes creating staff accounts with the bootstrap command, says
  that further staff accounts are created by a staff member through the API.
- **Deployment configuration:** none. No new variable, secret or container.
