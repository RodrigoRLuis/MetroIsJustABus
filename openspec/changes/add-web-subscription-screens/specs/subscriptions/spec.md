## ADDED Requirements

### Requirement: Passenger web control to follow a line, a stop or a trip

The web application SHALL show a signed-in passenger, on the screen of a line, a stop or a trip, whether they follow it, and SHALL let them follow it, pause, resume and stop following it through Notification's subscription operations, sending the passenger's token.
Implements: FR-SUB-01, FR-SUB-02, NFR-SEC-01, NFR-COM-05, NFR-COM-06

#### Scenario: Follow an item

- **WHEN** a signed-in passenger chooses "Follow" on a line, stop or trip they do not follow
- **THEN** the client sends `POST /api/v1/subscriptions` with the passenger's token and only `target_type` and `target_id`, and the control shows the item as followed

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

- **WHEN** reading the subscriptions or a follow action fails with `503`, a timeout or a gateway error
- **THEN** the control shows a translated message with the `correlation_id` and a retry action, and the rest of the screen keeps working

#### Scenario: Visitor or staff

- **WHEN** a visitor or a staff member opens a line, stop or trip
- **THEN** no follow control is shown and no subscription is read

#### Scenario: Session rejected

- **WHEN** Notification answers a subscription operation with `401`
- **THEN** the session ends with the "session expired" notice

### Requirement: Passenger web screen for own subscriptions

The web application SHALL list the signed-in passenger's subscriptions, newest first, each named from core's line, stop or trip with its state, and SHALL let the passenger pause, resume and remove each one.
Implements: FR-SUB-02, NFR-SEC-01, NFR-AVL-01

#### Scenario: Passenger consults own subscriptions

- **WHEN** a signed-in passenger opens the subscriptions screen
- **THEN** each subscription shows its type, the line code and name, the stop name, or the trip's line, first stop time and service day, whether it is paused, and a link to the item

#### Scenario: Pause, resume or remove from the list

- **WHEN** the passenger pauses, resumes or removes a subscription in the list
- **THEN** the list shows the change, and a subscription removed elsewhere (`404 SUBSCRIPTION_NOT_FOUND`) makes the list reload

#### Scenario: Core unavailable or item no longer in service

- **WHEN** core does not answer, or no longer lists the followed line, stop or trip
- **THEN** the subscription is still listed with its type and can be paused or removed, and its name reads as unavailable or no longer in service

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
