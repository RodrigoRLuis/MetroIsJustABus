## ADDED Requirements

### Requirement: Staff account creation is recorded without personal data

Core SHALL write exactly one audit entry when staff create a staff account, in the same transaction as the account,
with `entity_type` `account`, the new account's id, action `created`, the acting staff account's id and the
request's correlation id. Unlike other entities, its snapshot SHALL hold only the account id, role and creation
instant, never the email or display name.

Implements: FR-HIS-03, NFR-SEC-01, NFR-SEC-06

#### Scenario: Staff account creation is recorded

- **GIVEN** staff account `A` is signed in
- **WHEN** `A` creates the staff account `B` with email `rui@example.org` and display name `Rui`
- **THEN** core stores one entry with `entity_type` `account`, `entity_id` `B`, action `created`,
  `actor_account_id` `A` and the request's correlation id
- **AND** its `snapshot` holds exactly `account_id` `B`, `role` `staff` and `created_at`
- **AND** the audit read of that entry contains neither `rui@example.org` nor `Rui`.

#### Scenario: A rejected account creation records nothing

- **WHEN** staff try to create an account whose email is taken, or send an invalid body, or a passenger tries to
  create one
- **THEN** core stores no audit entry.

#### Scenario: Audit write fails during account creation

- **WHEN** writing the audit entry fails while staff create an account
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE`
- **AND** no account was created, so the same request can be sent again.

### Requirement: Audit read filters by account entries

The audit read SHALL accept `account` as a value of the `entity_type` filter, in addition to `stop`, `line`,
`schedule`, `trip` and `disruption`, and SHALL then return only entries of account creations.

Implements: FR-HIS-02, FR-HIS-03

#### Scenario: Staff accounts created by others

- **GIVEN** staff account `A` created a stop and the staff account `B`
- **WHEN** staff request `GET /api/v1/admin/audit-entries` with `entity_type` `account`
- **THEN** core answers `200` with only the entry for `B`, with action `created`.

#### Scenario: Passenger filters account entries

- **WHEN** a caller with role `passenger` requests audit entries with `entity_type` `account`
- **THEN** core answers `403` with error code `FORBIDDEN`.
