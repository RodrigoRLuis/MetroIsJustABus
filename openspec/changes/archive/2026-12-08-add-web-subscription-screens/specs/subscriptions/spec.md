## ADDED Requirements

### Requirement: Passenger web control to subscribe to a line, a stop or a trip

The web application SHALL show a signed-in passenger, on the screen of a line, a stop or a trip, whether they have a subscription to it, and SHALL let them create, pause, resume and remove that subscription through Notification's subscription operations, sending the passenger's token. The screens label these actions "Follow", "Pause", "Resume" and "Stop following".
Implements: FR-SUB-01, FR-SUB-02, NFR-SEC-01, NFR-COM-05, NFR-COM-06

#### Scenario: Subscribe to an item

- **WHEN** a signed-in passenger chooses "Follow" on a line, stop or trip without a subscription
- **THEN** the client sends `POST /api/v1/subscriptions` with the passenger's token and only `target_type` and `target_id`, and the control shows the subscription

#### Scenario: Pause, resume and stop following

- **WHEN** the passenger pauses, resumes or stops following an item they follow
- **THEN** the client sends `PATCH /api/v1/subscriptions/{subscription_id}` with `active` false or true, or `DELETE`, and the control shows the new state

#### Scenario: Repeated or concurrent subscribe

- **WHEN** Notification answers the subscribe with `409 SUBSCRIPTION_ALREADY_EXISTS`
- **THEN** the subscriptions are read again and the item shows as followed, without an error

#### Scenario: Subscription limit

- **WHEN** Notification answers `422 SUBSCRIPTION_LIMIT_REACHED`
- **THEN** the control says at most 100 lines, stops and trips can be followed

#### Scenario: Notification unavailable

- **WHEN** reading the subscriptions, or subscribing, pausing, resuming or removing, fails with `503`, a timeout or a gateway error
- **THEN** the control shows a translated message with the `correlation_id` and a retry action that repeats the read or the action, and the rest of the screen keeps working

#### Scenario: Visitor or staff

- **WHEN** a visitor or a staff member opens a line, stop or trip
- **THEN** no follow control is shown and no subscription is read

#### Scenario: Session rejected on an action

- **WHEN** Notification answers the passenger's subscribe, pause, resume or remove with `401`
- **THEN** the session ends, and the line, stop or trip screen shows the "session expired" notice with a link to sign in

#### Scenario: Session rejected on the background read

- **WHEN** Notification answers the subscriptions read with `401`
- **THEN** the session is kept, and the control says Notification could not confirm the sign-in, with a retry action; core and ticketing screens keep working

### Requirement: Passenger web screen for own subscriptions

The web application SHALL list the signed-in passenger's subscriptions, newest first, each named from core's line, stop or trip with its state and any active or planned disruption affecting it, and SHALL let the passenger pause, resume and remove each one.
Implements: FR-SUB-02, NFR-SEC-01, NFR-AVL-01

#### Scenario: Passenger consults own subscriptions

- **WHEN** a signed-in passenger opens the subscriptions screen
- **THEN** each subscription shows its type, the line code and name, the stop name, or the trip's line, first stop time and service day, whether it is paused, a link to the item, and the disruption highlight when a disruption affects it

#### Scenario: Trip past midnight

- **WHEN** a followed trip's first stop time is past 24:00 of its service day
- **THEN** the time is shown as the next day's time with the service day, as on the trip screen

#### Scenario: Trip cancelled

- **WHEN** a followed trip is cancelled
- **THEN** it is named as usual with its "Cancelled" status

#### Scenario: Trip withdrawn or run

- **WHEN** a followed trip is withdrawn, or its last stop's expected time has passed
- **THEN** it reads "No longer in service"

#### Scenario: Pause, resume or remove from the list

- **WHEN** the passenger pauses, resumes or removes a subscription in the list
- **THEN** the list shows the change, and a subscription removed elsewhere (`404 SUBSCRIPTION_NOT_FOUND`) makes the list reload

#### Scenario: Core unavailable or item no longer in service

- **WHEN** core does not answer, or no longer lists the followed line, stop or trip
- **THEN** the subscription is still listed with its type and can be paused or removed, and its name reads as unavailable or no longer in service

#### Scenario: Action fails

- **WHEN** pausing, resuming or removing a subscription in the list fails with `503`, a timeout or a gateway error
- **THEN** the subscription shows a translated message with the `correlation_id` and a retry action that repeats it

#### Scenario: No subscriptions

- **WHEN** the passenger has no subscriptions
- **THEN** the screen says so and explains that lines, stops and trips are followed from their own screens

#### Scenario: Visitor or staff

- **WHEN** a visitor or a staff member opens the subscriptions screen
- **THEN** nothing is read from Notification: the visitor is asked to sign in, and staff are told that subscriptions need a passenger account

### Requirement: Passenger web screen for notification preferences

The web application SHALL show the signed-in passenger's notification preferences as the four event types of interest, each a labelled checkbox, and SHALL replace the whole set with `PUT /api/v1/notification-preferences` when the passenger saves.
Implements: FR-SUB-03, NFR-SEC-01, NFR-USA-04

#### Scenario: Save preferences

- **WHEN** the passenger changes the selected event types and saves
- **THEN** the client sends the selected set with the passenger's token, and the screen says the preferences were saved

#### Scenario: No event type selected

- **WHEN** no event type is selected
- **THEN** the screen says no notifications will be received, and saving sends an empty list

#### Scenario: Notification unavailable

- **WHEN** reading or saving the preferences fails with `503`, a timeout or a gateway error
- **THEN** the preferences section shows a translated message with the `correlation_id` and a retry action, and the subscriptions stay usable

#### Scenario: Change while saving

- **WHEN** a save is in progress
- **THEN** the checkboxes and the save button are disabled until Notification answers

#### Scenario: Visitor, staff or rejected session

- **WHEN** a visitor or a staff member opens the subscriptions screen, Notification answers the preferences read with `401`, or answers the save with `401`
- **THEN** no preferences are read for the visitor or staff member; a `401` on the read is shown as Notification not confirming the sign-in, with a retry action; a `401` on the save ends the session with the "session expired" notice
