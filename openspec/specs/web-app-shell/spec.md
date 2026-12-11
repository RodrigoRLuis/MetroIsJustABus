# web-app-shell Specification

## Purpose

Provides the responsive passenger and staff web application shell, client-side routing, translation support, and resilient typed API integration with the three backend services.

## Requirements

### Requirement: Mobile-first responsive shell and area navigation
The web application SHALL render a mobile-first responsive layout with navigation and client-side routing separating passenger and staff areas, usable on both narrow phone viewports and desktop screens.
Implements: NFR-USA-01

#### Scenario: Passenger navigates on mobile and desktop viewports
- **WHEN** a user opens the application on a phone-sized viewport or a desktop viewport and selects a navigation link
- **THEN** the layout adapts without horizontal overflow and renders the selected route view

#### Scenario: Staff area is separated from passenger navigation
- **WHEN** a user navigates between passenger views and the staff area route
- **THEN** the application routes cleanly between passenger and staff shells and displays an explicit placeholder or access notice when unauthenticated

### Requirement: Typed backend API clients with correlation and error-code handling
The web application SHALL communicate with `core`, `ticketing`, and `notification` exclusively through versioned typed HTTP clients that propagate `X-Correlation-Id`, enforce request timeouts, and parse standard `error.code` envelopes.
Implements: NFR-AVL-03, NFR-COM-05

#### Scenario: Successful backend call propagates correlation ID
- **WHEN** a typed backend client issues a request to `core`, `ticketing`, or `notification`
- **THEN** it sends an `X-Correlation-Id` header and returns the typed response payload

#### Scenario: Backend returns a structured error envelope
- **WHEN** a backend responds with a non-2xx status and a JSON `{"error": {"code", "message", "correlation_id"}}` body
- **THEN** the client raises a typed error exposing `code`, `message`, and `correlation_id` without branching on `message`

#### Scenario: GET times out and retries once while POST is never retried
- **WHEN** a `GET` request times out
- **THEN** the client retries once after the configured backoff and fails with `REQUEST_TIMEOUT` if the retry also fails
- **AND** a `POST` request that times out fails with `REQUEST_TIMEOUT` without retrying

### Requirement: Per-backend graceful degradation
The web application SHALL isolate failures per backend service so that when one backend is unavailable or times out, only the UI sections depending on that backend show a degraded state while unrelated sections remain usable.
Implements: NFR-AVL-03

#### Scenario: Notification service is unavailable while core and ticketing are healthy
- **WHEN** `notification` fails its health or API request due to a network error, timeout, or HTTP 503
- **THEN** notification-dependent UI displays a translated degraded-service notice with the correlation ID
- **AND** `core` and `ticketing` views remain operational

### Requirement: Externalized multi-language translations
The web application SHALL load all user-facing text from translation dictionaries supporting English (`en`) by default and Portuguese (`pt`), without hard-coded user-facing strings in components.
Implements: NFR-USA-04

#### Scenario: User switches language between English and Portuguese
- **WHEN** the user toggles the application language from `en` to `pt`
- **THEN** all visible navigation labels, headings, and status messages update to the Portuguese translation strings

### Requirement: Basic WCAG 2.1 AA accessibility
The web app SHALL meet basic WCAG 2.1 AA on its main visitor, passenger and staff screens: no violation of the WCAG 2.0 and 2.1 level A and AA rules that an automated checker detects on the loaded screen, every form field labelled, sufficient text contrast, and sign-in and ticket purchase usable with the keyboard alone.
Implements: NFR-USA-03

#### Scenario: Visitor screens
- **WHEN** a visitor opens the home, lines, line, disruptions, tickets, account and staff access screens on a phone-sized screen and each has loaded its data
- **THEN** the automated check finds no WCAG 2.1 A or AA violation on any of them

#### Scenario: Signed-in screens
- **WHEN** a passenger opens subscriptions, notifications and tickets, and a staff member opens the staff menu, disruptions, lines and ticket types
- **THEN** the automated check finds no WCAG 2.1 A or AA violation on any of them

#### Scenario: Sign-in with the keyboard
- **WHEN** a passenger reaches the email field with Tab, types the email, moves to the password with Tab, types it and presses Enter
- **THEN** the passenger is signed in and sees their profile

#### Scenario: Ticket purchase with the keyboard
- **WHEN** a signed-in passenger tabs to Tickets in the primary navigation, presses Enter, tabs to a ticket type's Buy button and presses Enter
- **THEN** the focus is on Confirm payment, and Enter buys the ticket, which shows under My tickets
- **AND** Cancel gives the focus back to that type's Buy button

#### Scenario: A backend is unavailable
- **WHEN** a screen shows its error notice because its backend is unavailable
- **THEN** the notice is announced to assistive technology as an alert, as the component tests `test_nfr_com_05_gateway_error_shows_unavailable_with_retry`, `test_fr_tkt_02_ticket_types_unavailable_shows_retry`, `test_fr_acc_02_signin_dependency_unavailable_stores_no_token`, `test_fr_sub_03_preferences_unavailable_keeps_subscriptions` and `test_fr_dis_02_disruption_list_down_offers_retry` check
