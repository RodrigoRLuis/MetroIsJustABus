## ADDED Requirements

### Requirement: Staff read the audit trail in the web application

The web application SHALL show staff core's audit trail newest first, in pages, filtered by a period of Lisbon dates sent as UTC bounds, an item type, an item id and a staff account id. Each entry SHALL show its Lisbon time, the change, the item, the acting account id or that the account was anonymised, and the full snapshot.
Implements: FR-HIS-03, FR-HIS-02, FR-ACC-04, NFR-SEC-01, NFR-SEC-06, NFR-DAT-03, NFR-COM-05, NFR-AVL-03, NFR-USA-03, NFR-USA-04

#### Scenario: Staff open the audit trail

- **WHEN** staff open `/staff/audit` on `2026-12-07`
- **THEN** core receives the audit read with `from` `2026-12-01T00:00:00Z`, `until` `2026-12-08T00:00:00Z` and `limit` `50`, and the screen lists the entries newest first
- **AND** an entry by the signed-in account is marked as theirs, and disruptions and schedules link to their staff page

#### Scenario: Staff load further pages

- **WHEN** the first page has a `next_cursor` and staff choose Load more
- **THEN** core receives the same filters with that cursor, the entries are appended in order, and Load more disappears once `next_cursor` is null

#### Scenario: Staff filter the trail

- **WHEN** staff choose an item type, an item id, their own account and a period, and apply
- **THEN** core receives `entity_type`, the lower-case `entity_id` and `actor_account_id`, and the period's UTC bounds, from the first page

#### Scenario: The period includes a clock change

- **WHEN** staff choose `2026-10-25` to `2026-10-25`, or `2026-03-29` to `2026-03-29`
- **THEN** core receives `2026-10-24T23:00:00Z` to `2026-10-26T00:00:00Z` (25 hours), or `2026-03-29T00:00:00Z` to `2026-03-29T23:00:00Z` (23 hours)

#### Scenario: The whole trail

- **WHEN** staff clear both dates and apply
- **THEN** core receives the read without `from` and `until`

#### Scenario: Anonymised actor

- **WHEN** an entry has `actor_account_id` null
- **THEN** the screen shows "Anonymised account" for it, never an empty or broken value, and still shows its snapshot

#### Scenario: Input breaks a rule

- **WHEN** an item or account id is not a UUID, the last day is before the first, or only one date is given
- **THEN** the screen names the problem and sends nothing

#### Scenario: Not staff

- **WHEN** a visitor or a passenger opens `/staff/audit`
- **THEN** the screen shows that a staff account is required, and no audit read is sent

#### Scenario: Core refuses the token

- **WHEN** the audit read answers `401`
- **THEN** the session ends and the access notice says it expired
- **AND** when it answers `403`, the access notice is shown

#### Scenario: Core is unavailable

- **WHEN** the audit read answers `503` after its retry
- **THEN** the screen says the data is temporarily unavailable, with the correlation id and a retry that loads the trail again
