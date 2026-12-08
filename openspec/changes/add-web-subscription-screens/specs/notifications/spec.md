## ADDED Requirements

### Requirement: Passenger web screen for the notification history

The web application SHALL show the signed-in passenger's notifications, newest first, in pages of 20 linked by `next_cursor`, each as a translated sentence chosen by its `change_type` with details from its snapshot, when the change occurred and when it was delivered, in `Europe/Lisbon` time.
Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-DAT-03, NFR-USA-04

#### Scenario: Passenger consults the history

- **WHEN** a signed-in passenger opens the notifications screen
- **THEN** the client calls `GET /api/v1/notifications?limit=20` with the passenger's token and shows each notification's sentence, details, occurrence time and delivery time

#### Scenario: Notification details from the snapshot

- **WHEN** a notification is about a trip, a disruption, a schedule, a line or a stop
- **THEN** it shows the trip's line code, first stop time and service day with a link to the trip; the disruption's type, description and window; the schedule's name and validity; the line's code and name; or the stop's name

#### Scenario: Trip past midnight

- **WHEN** a trip notification's first stop time is past 24:00 of its service day
- **THEN** the time is shown as the next day's time with the service day, as on the trip screen

#### Scenario: Unknown change type or snapshot

- **WHEN** a notification has a `change_type` the web application does not know, or a snapshot without the expected fields
- **THEN** it is shown with a generic sentence for its event type, its times and no details

#### Scenario: Older notifications

- **WHEN** the passenger asks for older notifications and the last page had a `next_cursor`
- **THEN** the client reads the next page with that cursor and appends it, and the action disappears when `next_cursor` is null

#### Scenario: Empty history

- **WHEN** the passenger has no notifications
- **THEN** the screen says there are no notifications yet

#### Scenario: Notification unavailable

- **WHEN** reading a page fails with `503`, a timeout or a gateway error
- **THEN** the screen shows a translated message with the `correlation_id` and a retry action, keeps the notifications already shown, and the rest of the app keeps working

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the notifications screen, or Notification answers `401`
- **THEN** nothing is read for the visitor or staff member, who are asked to sign in or told it needs a passenger account, and a `401` ends the session with the "session expired" notice
