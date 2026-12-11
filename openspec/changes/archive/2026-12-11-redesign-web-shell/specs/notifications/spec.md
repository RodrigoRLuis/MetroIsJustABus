## ADDED Requirements

### Requirement: Unread notification badge in the web application
The web application SHALL show signed-in passengers a notification bell linking to their notifications, with notification's unread count in a badge, "9+" above nine and hidden at zero, read on load, sign-in, tab focus and every 60 s while visible.
Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05, NFR-USA-03

#### Scenario: Passenger has unread notifications
- **WHEN** a signed-in passenger opens the app and `GET /api/v1/notifications/unread-count` answers `{unread: 3}`
- **THEN** the bell shows a badge "3" and is announced as "Notifications, 3 unread notifications"

#### Scenario: Many or none unread
- **WHEN** the count is 12, or 0
- **THEN** the badge shows "9+", or is not shown

#### Scenario: Count refreshed
- **WHEN** the tab regains focus, or 60 s pass while it is visible
- **THEN** the count is read again and the badge follows it

#### Scenario: Hidden tab
- **WHEN** the tab is hidden
- **THEN** the count is not read until it becomes visible again

#### Scenario: Notification unavailable
- **WHEN** the count read answers `503`, times out or fails on the network
- **THEN** the badge is hidden, the bell still opens the notifications screen, and nothing else on the screen changes

#### Scenario: Visitor or staff
- **WHEN** a visitor or a staff member uses the app
- **THEN** no bell is shown and the count is never read

#### Scenario: Session refused
- **WHEN** the count read answers `401`
- **THEN** the session ends and the session-expired notice is shown

### Requirement: Read state on the web notifications screen
The web application SHALL highlight unread notifications on the passenger's notifications screen and, after the first page loads, mark them read with `POST /api/v1/notifications/read` up to the newest `delivered_at` shown, setting the badge to the count it answers.
Implements: FR-NOT-06, NFR-COM-05, NFR-COM-06, NFR-USA-03

#### Scenario: Opening the screen marks notifications read
- **WHEN** a passenger opens the notifications screen and the first page's newest notification was delivered at `2026-12-07T07:45:02.118420Z`
- **THEN** the client sends `{up_to: "2026-12-07T07:45:02.118420Z"}` once, with a 1 s timeout, and the badge shows the `unread` it answers

#### Scenario: Unread notifications highlighted
- **WHEN** a notification on the page has `read_at` null
- **THEN** it is marked with an "Unread" tag and a highlighted edge, not by colour alone, for the rest of the visit

#### Scenario: Empty history
- **WHEN** the first page has no notifications
- **THEN** nothing is marked read

#### Scenario: Marking fails
- **WHEN** the mark-read call answers `503`, times out or fails on the network
- **THEN** the list stays shown without an error message, the badge keeps its count, and the call is not retried until the next visit or Refresh

#### Scenario: Session refused while marking
- **WHEN** the mark-read call answers `401`
- **THEN** the session ends and the session-expired notice is shown
