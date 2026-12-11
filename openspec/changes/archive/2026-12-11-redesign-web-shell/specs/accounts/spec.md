## MODIFIED Requirements

### Requirement: Accounts change their password in the web application

The web application SHALL let a signed-in passenger or staff member change their password on the Account screen, SHALL check the new password's rules before sending, SHALL send the change once, and SHALL clear the password fields after every answer, except that a wrong current password clears only the current password field.
Implements: FR-ACC-03, FR-ACC-02, NFR-SEC-01, NFR-SEC-08, NFR-COM-05, NFR-COM-06, NFR-USA-03, NFR-USA-04

#### Scenario: Passenger changes their password
- **WHEN** a signed-in passenger types their current password, a new password of 12 or more characters and the same confirmation, and submits
- **THEN** core receives `POST /api/v1/accounts/me/password` with `current_password` and `new_password` and the passenger's token
- **AND** on `204` the screen confirms the change and the three fields are empty

#### Scenario: Staff changes their password
- **WHEN** a signed-in staff member submits a valid change
- **THEN** the same request is sent with the staff token and the change is confirmed

#### Scenario: Rules checked before sending
- **WHEN** the new password has fewer than 12 or more than 200 characters, the confirmation differs from it, or it equals the current password
- **THEN** the screen names the broken rule, nothing is sent, and the fields are kept

#### Scenario: Wrong current password or unchanged password
- **WHEN** core answers `422 CURRENT_PASSWORD_INCORRECT` or `422 PASSWORD_UNCHANGED`
- **THEN** the screen says which one, with the correlation id, and the session stays
- **AND** after `CURRENT_PASSWORD_INCORRECT` only the current password field is empty and the new password and its confirmation are kept, and after `PASSWORD_UNCHANGED` the three fields are empty

#### Scenario: Core unavailable or no answer
- **WHEN** core answers `503`, the proxy answers `502` or `504` because core crashed or did not answer, or the request times out after 1 s or fails on the network
- **THEN** the screen says the change could not be confirmed and may have gone through, and that a refused current password then means the new one is in use
- **AND** nothing is resent automatically, and the three fields are empty

#### Scenario: Session no longer valid
- **WHEN** core answers `401 AUTHENTICATION_REQUIRED`
- **THEN** the session ends, the screen asks the person to sign in again, and no password stays on screen

#### Scenario: Not signed in
- **WHEN** no one is signed in
- **THEN** the Account screen shows no Change password section

#### Scenario: Portuguese
- **WHEN** the language is Portuguese
- **THEN** the section's labels, rule messages and answers are in Portuguese
