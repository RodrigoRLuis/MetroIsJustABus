## ADDED Requirements

### Requirement: Staff screens are shown to the staff role only

The web application SHALL show the staff screens for stops, lines, schedules and trips only when the signed-in token has role `staff`, SHALL send that token with every staff request, and SHALL treat core's answer as the authority on the role.
Implements: FR-ACC-04, NFR-SEC-01

#### Scenario: Staff open the staff area

- **WHEN** a user signed in with role `staff` opens `/staff`
- **THEN** the screen links to stops, lines, schedules and trips, and each staff request carries the staff token

#### Scenario: A visitor or a passenger opens a staff screen

- **WHEN** a visitor, or a user signed in with role `passenger`, opens `/staff/stops` or another staff screen
- **THEN** the screen shows that a staff account is required, and no staff request is sent

#### Scenario: Core rejects the token

- **WHEN** core answers a staff request with `401`
- **THEN** the session ends and the screen asks the user to sign in again

#### Scenario: Core rejects the role

- **WHEN** core answers a staff request with `403 FORBIDDEN`
- **THEN** the screen shows that a staff account is required

### Requirement: Staff manage stops in the web application

The web application SHALL let staff list every stop with its status, create a stop with a name, latitude and longitude, edit an active stop and deactivate a stop after confirming, and SHALL show deactivated stops as read-only.
Implements: FR-NET-01, FR-NET-05

#### Scenario: Staff create and edit a stop

- **WHEN** staff create a stop with a name and a position, or change an active stop's name or position
- **THEN** core receives the values, and the list shows the stop as core returns it

#### Scenario: Staff deactivate a stop in use

- **WHEN** staff confirm the deactivation of a stop and core answers `422 STOP_IN_USE`
- **THEN** the screen says the stop is still used by a line, a trip to run or an open diversion, and the stop stays active in the list

#### Scenario: Deactivated stops are read-only

- **WHEN** the list holds a deactivated stop
- **THEN** it shows the stop's status and offers no edit or deactivation

### Requirement: Staff manage lines in the web application

The web application SHALL let staff list every line with its status, create a line with a code, a name and an ordered stop sequence with travel minutes, edit an active line's name and stops with the code shown read-only, and deactivate a line after confirming. It SHALL check the contract's stop sequence rules before sending.
Implements: FR-NET-02, FR-NET-05

#### Scenario: Staff create a line with its stops

- **WHEN** staff create a line with a code, a name and at least two active stops with travel minutes
- **THEN** core receives the stops in order with their travel minutes, and the list shows the new line

#### Scenario: The stop sequence breaks a rule

- **WHEN** the sequence has fewer than two stops, a first stop not at `0` minutes, decreasing travel minutes, more than `1440` minutes, or the same stop twice in a row
- **THEN** the form names the rule and sends nothing

#### Scenario: A stop is visited again

- **WHEN** the sequence visits a stop a second time, not in a row, as a circular or out-and-back line does
- **THEN** the form asks staff to confirm before sending

#### Scenario: The line code is taken

- **WHEN** core answers the creation with `409 LINE_CODE_TAKEN`
- **THEN** the form says another line uses the code and keeps the input

#### Scenario: A line with trips to run is deactivated

- **WHEN** staff confirm the deactivation of a line and core answers `422 LINE_IN_USE`
- **THEN** the screen says the line's schedules must be withdrawn first, and the line stays active

### Requirement: Staff define schedules in the web application

The web application SHALL let staff list a line's schedules with their status, create a draft schedule with a name, weekdays, a validity window, a priority and template trips, show a schedule with each template trip's computed stop times, and publish or withdraw a schedule after confirming.
Implements: FR-NET-03, FR-NET-04, FR-NET-05, NFR-DAT-03

#### Scenario: Staff create a draft schedule

- **WHEN** staff create a schedule with weekdays, a window of at most 90 days, a priority and template trips with a departure and a capacity
- **THEN** core receives them as entered, and the screen opens the new draft

#### Scenario: The schedule window or trips break a rule

- **WHEN** no weekday is chosen, `valid_to` is before `valid_from`, the window spans more than 90 days, or a template trip has no departure from `00:00` to `23:59` or a capacity below 1
- **THEN** the form names the rule and sends nothing

#### Scenario: A trip runs past midnight

- **WHEN** a template trip's computed stop time is `24:00` or later
- **THEN** the schedule shows the time on a 24-hour clock, marked as the next day

#### Scenario: Publication conflicts with another schedule

- **WHEN** staff publish a draft and core answers `409 SCHEDULE_CONFLICT`
- **THEN** the screen says a published schedule with the same priority shares a day, and the schedule stays a draft

#### Scenario: Staff withdraw a published schedule

- **WHEN** staff confirm the withdrawal of a schedule
- **THEN** core withdraws it, and the screen shows its new status with no publish action

### Requirement: Staff override a trip's capacity in the web application

The web application SHALL list a line's trips for a chosen service day with their Lisbon departure times, status and capacity, and SHALL let staff change the capacity of a `scheduled` trip whose first stop is expected after now.
Implements: FR-OCC-01, NFR-DAT-03

#### Scenario: Staff change the capacity of a trip to come

- **WHEN** staff set a new capacity of at least 1 for a scheduled trip that has not started
- **THEN** core receives it, and the list shows the trip with the capacity core returns

#### Scenario: Started or cancelled trips are read-only

- **WHEN** a trip is cancelled or withdrawn, or its first stop's expected time is at or before now
- **THEN** the list shows its capacity without a change action

#### Scenario: The trip started meanwhile

- **WHEN** core answers the change with `422 TRIP_STATE_INVALID`
- **THEN** the screen says the trip can no longer be changed and reloads the trips

#### Scenario: Times on a daylight-saving day

- **WHEN** the chosen service day is a day when Lisbon changes clocks
- **THEN** each trip's departure is shown in Lisbon local time for that instant

### Requirement: Staff writes are confirmed or reported as unconfirmed

The web application SHALL wait up to 10 s for each staff write without retrying it automatically. It SHALL report a write without a definitive answer as not confirmed and reload the affected list. It SHALL offer to send an update, deactivation, publication, withdrawal or capacity change again, and SHALL ask staff to check the list before creating again.
Implements: NFR-COM-05, NFR-COM-06, NFR-AVL-03

#### Scenario: Core is down during a write

- **WHEN** a staff write times out, the connection fails, or core answers `503`
- **THEN** the screen says the change was not confirmed, with the correlation id, reloads the list, and the request was sent once

#### Scenario: Another staff member is changing the same item

- **WHEN** core answers a write with `409 CONCURRENT_CHANGE`
- **THEN** the screen says nothing was changed and offers to send the change again

#### Scenario: A create is not confirmed

- **WHEN** the creation of a stop, line or schedule is not confirmed
- **THEN** the screen asks staff to check the reloaded list before creating it again, and does not resend it by itself
