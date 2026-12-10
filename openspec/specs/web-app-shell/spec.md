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
