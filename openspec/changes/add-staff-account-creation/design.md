# Design

## Context

See proposal.md, Why. What already exists in core and shapes this design:

- `AccountService.create(email, password, display_name, role)` hashes with argon2id and inserts. The repository
  maps the unique index `accounts_email_lower_key` (`lower(email)`) to `EmailAlreadyRegistered`, so
  case-insensitive uniqueness and the concurrent-registration race are already decided by the database
  (invariant 4).
- `core/accounts/api.py` already has the validators for registration: `email`, `text(12, 200)` for the password,
  `text(1, 100)` for the display name, and `body()`, which rejects unknown fields.
- `require_auth(role="staff")` answers `401`/`403` before the handler runs (invariant 2).
- `AuditLog(connection, actor)` writes one row on the command's own connection, and turns a database error into
  `DependencyUnavailable`. `connect()` commits on success and rolls back on an exception. Every other staff write
  (network, schedules, trips, disruptions) builds its service with an `AuditLog` bound to the signed-in staff id.
- `audit_entries.entity_type` is limited by the check `audit_entries_entity_type_check` (migration 012), and by
  `ENTITY_TYPES` in `core/audit/model.py`, which the read filter validates against.
- Migration 013 is taken by `add-rolling-trip-generation` (PR #168), so this change takes 014.

## Goals / Non-Goals

**Goals:**

- Reuse the registration validation, hashing, uniqueness and error mapping unchanged, so a staff-created account
  is indistinguishable from a bootstrap one except for its display name.
- One transaction per creation: account row and audit entry commit together or not at all.

**Non-Goals:**

- No new error code, event, container, environment variable or ADR. The change stays inside core and the
  `accounts` and `history-audit` capabilities.
- No pagination of the staff list (see TD-004).

## Decisions

### TD-001: Separate staff endpoint, not a `role` field on registration

Serves FR-ACC-04, NFR-SEC-01.

Staff creation is `POST /api/v1/admin/accounts`, guarded by `require_auth(role="staff")`. It has its own body
schema `StaffAccountCreation`, with the same three fields as `AccountRegistration` and no `role`. The role is
always `staff`, set by the service.

- *Alternative: accept `role` in `POST /api/v1/accounts` when the caller is staff.* Rejected. One endpoint would
  then be public for one role and staff-only for another, and `role: staff` in a registration body is today's
  `400` case in the `accounts` spec. The project convention puts staff endpoints under `/api/v1/admin/`.
- *Alternative: a `role` field in the admin body, so staff could also create passengers.* Rejected. Nobody asked
  for it, and a passenger created by staff would have a password chosen by someone else.

### TD-002: A taken email is always `409`, never a promotion

Serves FR-ACC-04, NFR-SEC-01.

The service calls `create(..., STAFF)` directly, with no lookup first. The unique index answers every taken email
with `EmailAlreadyRegistered`, which maps to `409 EMAIL_ALREADY_REGISTERED`, the code clients already handle. That
covers passengers, staff and the concurrent race with one database rule.

- *Alternative: `ensure_staff`, as the bootstrap command does (no-op for an existing staff account).* Rejected. For
  an API caller, a silent `200`/`201` for someone else's existing account would hide that the password they chose
  was not set. The bootstrap command needs idempotency because it is re-run on deploy; the API does not.
- *Alternative: promote a passenger.* Rejected by the issue and TD-007 of the accounts change: the passenger chose
  their password and their data, and a promotion would grant staff rights to credentials staff never saw.

### TD-003: No `Idempotency-Key`; the email is the natural key

Serves NFR-COM-06.

A retry after a lost response answers `409` and creates nothing, because the email is unique. The client can
confirm the result with the staff list. This is the same as passenger registration, which takes no key either.
The web client does not retry the `POST` (accounts spec: only `GET` calls are retried).

- *Alternative: take an `Idempotency-Key` and store the first response.* Rejected. It would need a new table or a
  reuse of the trips' idempotency store for one rare staff action, and the response would hold an email in a
  replay store. The `409` on retry is already safe, which is what invariant 5 asks.

### TD-004: The staff list is one unpaginated page under `items`, with a required `role=staff`

Serves FR-ACC-04, NFR-SEC-06.

`GET /api/v1/admin/accounts?role=staff` returns `{"items": [...]}`, every active staff account ordered by
`created_at, id`. The query is `WHERE role = 'staff' AND deleted_at IS NULL`. Staff accounts number in the tens, so
there is no cursor. The wrapper object leaves room to add `cursor`/`next_cursor` later as optional, compatible
additions. `role` is required with the single allowed value `staff`. The URL then matches the issue and a later
filter stays compatible, but the endpoint can never become a way to read passengers' emails.

- *Alternative: `GET /api/v1/admin/staff-accounts` without a filter.* Equally valid. Rejected only to follow the
  URL the issue and web issue #157 already name.
- *Alternative: accept `role=passenger` too.* Rejected. Passenger emails are personal data, and no requirement lets
  staff read them (invariant 1 lists the only cross-account staff reads).

### TD-005: The audit snapshot of an account holds no personal data

Serves FR-HIS-03, NFR-SEC-06.

The entry is `entity_type` `account`, `entity_id` the new account id, action `created`. Its snapshot is
`{"account_id", "role", "created_at"}`, not the response body. Audit entries are append-only (TD-004 of
add-history-and-audit revokes `UPDATE` and `DELETE`), and only the actor is ever anonymised. An email in a snapshot
could therefore never be erased, and the audit read promises never to show a name or email
(`test_nfr_sec_06_audit_read_returns_no_name_or_email`). The account id is enough to join with the staff list while
the account exists.

- *Alternative: the full response body, like every other entity.* Rejected for the reasons above. The spec states
  the exception explicitly in the added `Staff account creation is recorded without personal data` requirement.
- *Alternative: no audit entry, only a log line.* Rejected. Granting staff access is the change an audit trail most
  needs to show (FR-HIS-03).

### TD-006: Migration replaces the `entity_type` check, keeping the old values

Serves FR-HIS-03, NFR-MNT-02.

`core/migrations/014_audit_account_entity.sql` drops `audit_entries_entity_type_check` and adds it again with
`account`. 013 is taken by `add-rolling-trip-generation` (PR #168). The action check already contains `created`, so
it is unchanged.

The migration declares `-- depends: 012_audit_entries`. yoyo rolls back a migration only together with the
migrations that declare a dependency on it. Without that line, a rollback of 012 would drop `audit_entries` and leave
014 marked as applied, so re-applying 012 would bring back the five-value check. With the line, a rollback of 012
first rolls back 014. `test_fr_his_03_migration_012_rollback_drops_audit_entries` found this when it failed during
implementation.

The rollback restores the five-value check, and refuses with a clear error while an `account` entry exists. The
check would fail otherwise, and deleting entries would break the append-only rule. Migrations 008 and 009 refuse
their rollbacks the same way. Here `test_fr_his_03_account_entity_rollback_refused_while_account_entry_exists`
covers it. Compatibility: the previous release never writes `account`, so it runs unchanged against the migrated
schema.

- *Alternative: drop the check altogether and rely on `ENTITY_TYPES`.* Rejected by invariant 4.

### TD-007: Service shape

Serves FR-ACC-04, FR-HIS-03.

`AccountService` gets an optional `audit: AuditRecorder` and two methods: `create_staff(email, password,
display_name, correlation_id)`, which calls `create(..., STAFF)` and then `audit.record("account", ...)`, and
`list_staff()`. The handler builds the service with `AuditLog(connection, g.principal.account_id)` inside one
`connect()`, as the network handlers do. The handler logs `Staff account created actor_account_id=<actor>
account_id=<new>`, never the email or name. `account_json` is reused for the response and the list items,
so the response matches the `Account` schema.

### Cross-component interactions

There are none. The two endpoints are synchronous REST calls from web to core (NFR-COM-04: staff wait for the
answer to show it). They follow the existing core client rules: the consultation timeout, `GET` retried once, the
`POST` never retried. No event is written, because no other component keeps a copy of accounts other than through
`core.account.deleted`, and ticketing and notification never need to know an account is staff. So there is no new
consistency mechanism. When core's database is down, both answer `503 DEPENDENCY_UNAVAILABLE` (NFR-COM-05).

### Data

Owner: core. New rows are ordinary `accounts` rows with role `staff`, kept until a later change adds a way to
delete or disable staff accounts. The account is not deletable through `DELETE /api/v1/accounts/me` today. The new
audit entries follow the existing audit retention: kept forever, actor anonymised after two years (NFR-DAT-01).
They hold no personal data (TD-005).

## Risks / Trade-offs

- [Any staff member can create more staff, so one leaked staff password lets the attacker create lasting accounts.]
  → Each creation is in the audit trail with the actor. The list shows who has access. Disabling accounts is a
  documented follow-up, not part of this change.
- [The new staff member keeps the password the colleague chose until #158 lands.] → This is stated in the issue.
  #158/#159 add self-service password change. The README says to share the initial password out of band and change
  it once possible.
- [Web PR #161 types `entity_type` as a closed union and has no label for `account`.] → Coordinated before merge.
  The web adds the label `Staff account created` in #157 or #161, and an entry of an unknown type falls back to the
  raw type. Adding an enum value to the contract is backward-compatible for the HTTP shape, but not for an
  exhaustive UI.
- [Migration number collision with `add-rolling-trip-generation`.] → Checked on `main` and the open PRs: PR #168
  takes 013, and no other open PR takes 014. Check again right before merge.
- [argon2id hashing makes the endpoint cost about as much as registration.] → Acceptable for a staff-only action.

## Migration Plan

1. Merge the contract, migration and code together, in one PR. Migrations run on core start, as today.
2. Deploy core. The web keeps working, because it never calls the new endpoints until #157 ships.
3. Rollback: redeploy the previous core image. The previous release ignores the new endpoints and never writes
   `account`, so the migrated schema is compatible. Run the migration rollback only when no `account` entry exists;
   it refuses otherwise. Accounts created meanwhile stay, and they are ordinary staff accounts.

## Open Questions

None open.

- *Resolved 2026-12-10: no explicit requirement in `requirements.md`.* The question was whether to add one such as
  "Staff shall be able to create staff accounts" (Could). The human author of this change decided against it
  before the PR was opened. Staff accounts are part of FR-ACC-04, as the bootstrap command already is, so the
  change stays traced to FR-ACC-04 and adds no new ID. Adding one later would change only the `Implements:` lines
  and the proposal's requirement list, not the behaviour.
