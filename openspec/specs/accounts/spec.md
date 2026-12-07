# accounts Specification

## Purpose

Enables passengers to register, sign in and sign out, manage their profile, and delete their account in the web application while restricting staff views to authenticated staff users.

## Requirements

### Requirement: Passenger account registration
The web application SHALL provide a passenger sign-up form that submits `email`, `password` (minimum 12 characters), and `display_name` to Core `POST /api/v1/accounts` and handles duplicate-email or validation errors cleanly. All account screen text SHALL come from the `en`/`pt` translation files and the forms SHALL be usable on phone-width screens.
Implements: FR-ACC-01, NFR-USA-01, NFR-USA-04

#### Scenario: Passenger registers a new account
- **WHEN** an unauthenticated user submits valid `email`, `password`, and `display_name` on the sign-up form
- **THEN** the client sends `POST /api/v1/accounts` and displays a confirmation prompting the user to sign in

#### Scenario: Registration fails with duplicate email
- **WHEN** Core returns `409` with `error.code` `EMAIL_ALREADY_REGISTERED`
- **THEN** the sign-up form displays a translated duplicate-email error with the correlation ID

### Requirement: User authentication and session management
The web application SHALL allow passengers and staff to sign in via Core `POST /api/v1/sessions`, store the issued JWT in `sessionStorage`, attach `Authorization: Bearer <token>` on authenticated requests, and clear the session on sign-out. Every Core account call SHALL use a timeout, and only `GET` calls SHALL be retried.
Implements: FR-ACC-02, NFR-COM-04, NFR-COM-05, NFR-COM-06

#### Scenario: User signs in and signs out
- **WHEN** a user submits valid credentials on the sign-in form
- **THEN** the client stores the returned `access_token` in `sessionStorage`, loads the user profile via `GET /api/v1/accounts/me` with the bearer header, and clears the token when the user clicks sign-out

#### Scenario: Sign-in fails with invalid credentials or Core unavailable
- **WHEN** Core returns `401` (`INVALID_CREDENTIALS`) or `503` (`DEPENDENCY_UNAVAILABLE`)
- **THEN** no token is stored and a translated error message with `correlation_id` is displayed

### Requirement: Authenticated profile viewing and editing
The web application SHALL display the authenticated user's `email`, `display_name`, `role`, and `created_at` (formatted in the `Europe/Lisbon` time zone) from `GET /api/v1/accounts/me` and allow updating `display_name` via `PATCH /api/v1/accounts/me`. When the profile cannot be loaded, the page SHALL stay usable instead of rendering empty.
Implements: FR-ACC-03, NFR-AVL-03

#### Scenario: Authenticated user updates profile display name
- **WHEN** a signed-in user submits a new `display_name` on the profile form
- **THEN** the client sends `PATCH /api/v1/accounts/me` with the bearer token and updates the displayed profile

#### Scenario: Expired or missing token clears session on profile request
- **WHEN** `GET` or `PATCH /api/v1/accounts/me` returns `401` (`AUTHENTICATION_REQUIRED`)
- **THEN** the stored token is cleared and the user is returned to the sign-in view with an authentication-required notice

#### Scenario: Profile load fails because Core is unavailable
- **WHEN** `GET /api/v1/accounts/me` fails with `503` (`DEPENDENCY_UNAVAILABLE`) or `REQUEST_TIMEOUT` after its retry
- **THEN** the stored token is kept, the page shows a translated error with the `correlation_id`, a retry action that repeats the request, and the sign-out action

### Requirement: Account deletion
The web application SHALL allow an authenticated passenger to delete their account via `DELETE /api/v1/accounts/me` after explicit confirmation, clearing the local session upon `204` success.
Implements: FR-ACC-05

#### Scenario: Passenger confirms account deletion
- **WHEN** an authenticated user confirms account deletion
- **THEN** the client sends `DELETE /api/v1/accounts/me` with the bearer token, clears `sessionStorage`, and returns to the unauthenticated state

#### Scenario: Account deletion with an expired or missing token
- **WHEN** `DELETE /api/v1/accounts/me` returns `401` (`AUTHENTICATION_REQUIRED`)
- **THEN** the stored token is cleared and the user is returned to the sign-in view with an authentication-required notice

#### Scenario: Account deletion fails because Core is unavailable
- **WHEN** `DELETE /api/v1/accounts/me` fails with `503` (`DEPENDENCY_UNAVAILABLE`) or `REQUEST_TIMEOUT`
- **THEN** the request is not retried, the session and profile are kept, and a translated error with the `correlation_id` is displayed

### Requirement: Staff area role gating
The web application SHALL show the staff navigation link and render staff operations only when the authenticated session carries `role: "staff"`.
Implements: FR-ACC-04

#### Scenario: Unauthenticated user or passenger accesses staff route
- **WHEN** an unauthenticated user or a user with `role: "passenger"` navigates to `/staff`
- **THEN** the `Staff` navigation link is not shown and `/staff` renders an access-restricted notice instead of staff operations

#### Scenario: Authenticated staff user accesses staff route
- **WHEN** a user signed in with a JWT claiming `role: "staff"` navigates to `/staff`
- **THEN** the `Staff` navigation link is visible and `/staff` renders the staff operations view
