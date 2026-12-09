## ADDED Requirements

### Requirement: Passenger web section for notification time windows

The web application SHALL show the signed-in passenger's notification time windows on the subscriptions screen, SHALL let the passenger add, change and remove windows, each with its days, a start and an end, and SHALL replace the whole list with `PUT /api/v1/notification-preferences/time-windows` when the passenger saves.
Implements: FR-SUB-04, NFR-SEC-01, NFR-COM-03, NFR-COM-05, NFR-COM-06, NFR-AVL-03, NFR-DAT-03, NFR-USA-01, NFR-USA-03, NFR-USA-04

#### Scenario: Passenger without windows

- **WHEN** a passenger whose `GET` answers an empty `time_windows` list opens the subscriptions screen
- **THEN** the windows section says notifications arrive at any time

#### Scenario: Passenger adds and saves a window

- **WHEN** the passenger adds a window, ticks `Fri` then `Mon`, sets `07:00` to `09:30` and saves
- **THEN** the client sends `{"time_windows": [{"days": ["mon", "fri"], "start": "07:00", "end": "09:30"}]}` with the passenger's token, the section says the windows were saved, and the same window is shown when the screen is opened again

#### Scenario: Passenger changes and removes windows

- **WHEN** the passenger with two stored windows changes the end of the first and removes the second, then saves
- **THEN** the client sends a list with the changed first window only
- **AND** when the passenger then removes the last window and saves, the client sends an empty list and the section says notifications arrive at any time

#### Scenario: Window past midnight or for the whole day

- **WHEN** a window runs from `22:00` to `02:00`, or from `00:00` to `00:00`
- **THEN** the section says the first runs until 02:00 the next day and the second all day, and saving sends the times as typed

#### Scenario: Window on a clock-change day

- **WHEN** the passenger saves a window for `sun` from `07:00` to `09:30`, a Sunday on which Lisbon changes its clock
- **THEN** the client sends `07:00` and `09:30` unchanged, with no conversion to UTC, so Notification reads them on the Lisbon wall clock on both sides of the change

#### Scenario: Notification unavailable

- **WHEN** reading or saving the windows fails with `503`, a timeout or a gateway error
- **THEN** the section shows a translated message with the `correlation_id` and a retry action, a repeated save sends the same body, and the subscriptions and event types stay usable

#### Scenario: Change while saving

- **WHEN** a save is in progress
- **THEN** the windows, the add button and the save button are disabled until Notification answers

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the subscriptions screen, or Notification answers the windows read or the save with `401`
- **THEN** no windows are read for the visitor or staff member; a `401` on the read is shown as Notification not confirming the sign-in, with a retry action; a `401` on the save ends the session with the "session expired" notice

### Requirement: Time windows checked before sending

The web application SHALL send only time window lists the contract accepts, and SHALL keep the passenger's input when Notification refuses a list.
Implements: FR-SUB-04, NFR-SEC-08

#### Scenario: A window breaks a rule

- **WHEN** the passenger saves a window without days, or with an empty start or end
- **THEN** the section names the problem and sends nothing
- **AND** at 10 windows, adding another window is not offered and the section says 10 is the most

#### Scenario: Notification refuses the list

- **WHEN** the save answers `400` with code `VALIDATION_ERROR`
- **THEN** the section shows a translated sentence with Notification's message, keeps every window the passenger typed, and offers no retry
