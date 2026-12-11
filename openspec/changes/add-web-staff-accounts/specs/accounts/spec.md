## ADDED Requirements

### Requirement: Staff accounts screen in the web application

The web application SHALL let a signed-in staff member list the active staff accounts and create a staff account from an email, a display name and an initial password, checked against core's rules before sending. It SHALL keep the input when a creation fails and SHALL never show the password again after sending.

Implements: FR-ACC-04, FR-ACC-02, NFR-SEC-01, NFR-SEC-06, NFR-COM-05, NFR-COM-06, NFR-USA-04

#### Scenario: Staff see who has staff access

- **GIVEN** staff are signed in
- **WHEN** they open **Staff accounts** from the staff menu
- **THEN** the web app sends `GET /api/v1/admin/accounts?role=staff` with the staff token
- **AND** lists each account's email, display name and creation date in Lisbon time, in core's order.

#### Scenario: Staff create a staff account

- **GIVEN** staff fill in `rui@example.org`, `Rui` and the same 12-character password twice
- **WHEN** they press **Create staff account**
- **THEN** the web app sends `POST /api/v1/admin/accounts` once, with the staff token and only the email, password and display name
- **AND** on `201` it confirms the creation for `rui@example.org`, clears the form, reloads the list and says to share the password privately and change it on the Account screen
- **AND** the password appears nowhere on the screen.

#### Scenario: Input broken before sending

- **WHEN** the email has no `@` or no dot in its domain, the display name is blank, the password has 11 characters, or the two passwords differ
- **THEN** the web app sends no request, names the broken rule in a translated message and keeps the input.

#### Scenario: Email already registered

- **WHEN** core answers `409` with error code `EMAIL_ALREADY_REGISTERED`, for a passenger's or a staff member's email
- **THEN** the web app says in a translated message that the email already has an account
- **AND** keeps the input and does not resend.

#### Scenario: Core down or no answer during creation

- **WHEN** the creation answers `503`, or gets no answer within 10 seconds
- **THEN** the web app says the creation may have happened, reloads the list, keeps the input and offers **Send again**
- **AND** sending again creates at most one account, because core answers a taken email with `409 EMAIL_ALREADY_REGISTERED`.

#### Scenario: Send again finds the account already created

- **GIVEN** a creation answered `503` after core had committed it
- **WHEN** staff press **Send again** and core answers `409 EMAIL_ALREADY_REGISTERED`
- **THEN** the web app reloads the list and says that the earlier attempt created the account if its email is listed, rather than asking for another email
- **AND** keeps the input and does not offer **Send again**.

#### Scenario: Core down while listing

- **WHEN** the list answers `503`
- **THEN** the web app shows a translated message with the correlation id and a retry, and the creation form stays usable.

#### Scenario: Passenger, visitor or ended session

- **WHEN** a passenger or a visitor opens `/staff/accounts`
- **THEN** the web app shows the access notice, shows no **Staff accounts** entry and sends no request to `/api/v1/admin/accounts`
- **AND** when core answers a staff request with `401` the session ends, and with `403` the access notice replaces the screen.
