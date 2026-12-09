## MODIFIED Requirements

### Requirement: Passenger web screen for the notification history

The web application SHALL show the signed-in passenger's notifications, newest first, in pages of 20 linked by `next_cursor`, each as a translated sentence chosen by its `change_type`, and for `core.trip.reinstated` also by its `event_type`, with details from its snapshot, when the change occurred and when it was delivered, in `Europe/Lisbon` time.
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

#### Scenario: Times across a daylight-saving change

- **WHEN** a notification happened or was delivered on the day Lisbon changes its clocks
- **THEN** its times are shown in the Lisbon time that applied at that instant

#### Scenario: Reinstated trip that stays cancelled

- **WHEN** a notification has `change_type` `core.trip.reinstated` and `event_type` `cancellation`
- **THEN** its sentence says the trip is back in the schedule but stays cancelled

#### Scenario: Reinstated trip that runs again

- **WHEN** a notification has `change_type` `core.trip.reinstated` and `event_type` `schedule_change`
- **THEN** its sentence says the trip runs again

#### Scenario: Unknown change type

- **WHEN** a notification has a `change_type` the web application does not know
- **THEN** it is shown with its event type, the generic sentence "Something you follow changed", its times and no details

#### Scenario: Incomplete or invalid snapshot

- **WHEN** a notification has a known `change_type` but its snapshot lacks the expected fields or has a time that is not a valid date
- **THEN** it is shown with its own sentence and its times, without the details that cannot be read, and the screen keeps working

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

- **WHEN** a visitor or a staff member opens the notifications screen, or Notification answers a page read with `401`
- **THEN** nothing is read for the visitor or staff member, who are asked to sign in or told it needs a passenger account; a `401` is shown as Notification not confirming the sign-in, with a retry action, and the session is kept
