## ADDED Requirements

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
