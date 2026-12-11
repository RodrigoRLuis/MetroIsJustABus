# web-app-shell Specification

## Purpose

Provides the responsive passenger and staff web application shell, client-side routing, translation support, and resilient typed API integration with the three backend services.

## Requirements

### Requirement: Mobile-first responsive shell and area navigation
The web application SHALL render a mobile-first top bar whose app name links home, a primary navigation of Lines & Stops, Disruptions, Tickets and, for staff, Operations, shown as a bottom bar on phone screens, and an account area on the right, usable on phone and desktop screens without horizontal overflow.
Implements: NFR-USA-01

#### Scenario: Passenger navigates on mobile and desktop viewports
- **WHEN** a user opens the application on a phone-sized viewport or a desktop viewport and selects a link of the primary navigation
- **THEN** the layout adapts without horizontal overflow and renders the selected route view

#### Scenario: Logo returns home
- **WHEN** a user selects the logo in the top bar, named "MetroIsJustABus"
- **THEN** the home page is shown, and there is no separate Home link

#### Scenario: Staff area is separated from passenger navigation
- **WHEN** a user opens the staff area route
- **THEN** staff see the staff area, reached from Operations in the primary navigation, and a visitor or a passenger sees an access notice and no link to the staff area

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
The web application SHALL isolate failures per backend so that when one backend is unavailable or times out, only the sections depending on it show a translated notice with the correlation ID and a retry, while unrelated sections stay usable, and SHALL show no shell-wide degradation banner.
Implements: NFR-AVL-03

#### Scenario: Notification service is unavailable while core and ticketing are healthy
- **WHEN** `notification` fails an API request due to a network error, timeout, or HTTP 503
- **THEN** notification-dependent UI displays a translated degraded-service notice with the correlation ID
- **AND** `core` and `ticketing` views remain operational

#### Scenario: No shell banner
- **WHEN** a backend is unavailable and the user opens a screen that does not use it
- **THEN** the screen shows no degradation banner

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

### Requirement: Top bar menu for everyone
The web application SHALL show, at the end of the top bar, a Sign in button and a gear menu to visitors, and an avatar with their initials to signed-in users, opening one keyboard-usable menu with the language choice, the theme choice and System status for everyone, and Settings, Subscriptions for passengers, Staff operations for staff and Sign out for signed-in users, and SHALL keep every setting out of the page footer.
Implements: FR-ACC-02, FR-ACC-03, NFR-USA-03, NFR-USA-04, NFR-AVL-03

#### Scenario: Visitor sees Sign in and the gear
- **WHEN** a visitor opens any screen
- **THEN** the top bar shows a Sign in button that opens the account screen, with the gear menu to its right and no avatar

#### Scenario: Visitor opens the gear menu
- **WHEN** a visitor selects the gear
- **THEN** a menu opens with the language choice, the theme choice and System status, and without Settings, Subscriptions, Staff operations or Sign out

#### Scenario: Passenger opens the menu
- **WHEN** a signed-in passenger selects the avatar
- **THEN** a menu opens with Settings, Subscriptions, the language choice, the theme choice, System status and Sign out, and without Staff operations

#### Scenario: Staff opens the menu
- **WHEN** a signed-in staff member selects the avatar
- **THEN** the menu offers Settings, Staff operations, the language choice, the theme choice, System status and Sign out

#### Scenario: Language and theme reached without scrolling
- **WHEN** a user on a long screen opens the menu and chooses Português or Dark
- **THEN** the interface switches language or theme at once, the menu stays open, and the page footer holds no setting

#### Scenario: Menu closes by keyboard
- **WHEN** the menu is open, the focus is inside it and the user presses Escape
- **THEN** the menu closes and the focus returns to the gear or the avatar

#### Scenario: Menu closes on a link or outside press
- **WHEN** the user follows a menu link or presses outside the menu
- **THEN** the menu closes

#### Scenario: Initials from the display name
- **WHEN** the signed-in account's display name is "Ana Maria Silva"
- **THEN** the avatar shows "AM"

### Requirement: Light and dark colour themes
The web application SHALL define its colours once as tokens for a light and a dark theme meeting WCAG 2.1 AA contrast, follow the system setting by default, offer Light, Dark or System kept in the browser, and apply the theme before the first paint.
Implements: NFR-USA-03

#### Scenario: Default follows the system
- **WHEN** a user with no stored choice opens the app on a system set to dark
- **THEN** the page is painted in the dark theme from the first frame

#### Scenario: Choice is kept
- **WHEN** a user chooses Light and reloads the page
- **THEN** the page is painted in the light theme whatever the system setting

#### Scenario: System changes while following it
- **WHEN** the choice is System and the system switches between light and dark
- **THEN** the page switches theme without a reload

#### Scenario: Contrast in both themes
- **WHEN** the palette is checked
- **THEN** every text colour pair is at least 4.5:1 and every input edge and focus ring is at least 3:1 against its background, in both themes

#### Scenario: Stored choice cannot be read
- **WHEN** the browser blocks or holds an unknown value under the theme key
- **THEN** the theme follows the system setting and the app works

### Requirement: Home page with quick actions and summaries
The web application SHALL show a home page with quick actions to the lines, disruptions and tickets, the disruptions in effect, and for a signed-in passenger their usable tickets and followed lines, each block loading and failing on its own.
Implements: FR-INF-07, FR-TKT-06, FR-SUB-02, NFR-AVL-03, NFR-USA-02

#### Scenario: Visitor opens the home page
- **WHEN** a visitor opens the home page
- **THEN** it shows the welcome, the three quick actions each with its section's icon, and under "Disruptions in effect" every active disruption by start, highlighted, and no tickets or followed lines; Buy a ticket opens the Buy tickets tab

#### Scenario: More than three disruptions in effect
- **WHEN** five disruptions are active
- **THEN** all five are in the block's list, which is as tall as the first three and scrolls, and which is a named keyboard stop; with three or fewer it does not scroll and is no keyboard stop

#### Scenario: Passenger opens the home page
- **WHEN** a signed-in passenger opens the home page
- **THEN** it also shows up to three of their usable tickets with journeys left and their active followed lines with code and name, each linking to its screen

#### Scenario: One backend down
- **WHEN** ticketing answers `503` or times out while core and notification answer
- **THEN** the tickets block shows a translated notice with the correlation ID and a retry, and the other blocks and quick actions work

#### Scenario: Staff on the home page
- **WHEN** a staff member opens the home page
- **THEN** no passenger tickets or followed lines are read or shown

### Requirement: System status screen
The web application SHALL offer a System status screen, linked from the top bar menu and the staff area, showing each backend's health with its error code and correlation ID when unavailable, and a Check again action.
Implements: NFR-AVL-03

#### Scenario: All backends ready
- **WHEN** a user opens System status and every backend reports ready
- **THEN** each backend is shown as operational

#### Scenario: One backend unavailable
- **WHEN** notification's health check answers `503` with code `NOTIFICATION_UNAVAILABLE`
- **THEN** notification is shown as unavailable with that code and the correlation ID, and core and ticketing as operational

#### Scenario: Check again
- **WHEN** the user selects Check again
- **THEN** every backend's health is read again and shown

### Requirement: Long lists shown in steps
The web application SHALL show the first 15 items of a list its backend answers in full, with a Show more button centred under the list stating how many remain that adds 15 more and moves the focus to the first item it revealed, and SHALL start again from 15 on a new search.
Implements: NFR-USA-01, NFR-USA-03

#### Scenario: List longer than one step
- **WHEN** a screen lists 40 lines, stops, disruptions, ticket types, tickets, subscriptions, or staff stops, lines, ticket types, schedules or trips
- **THEN** the first 15 are shown with "Show more (25 left)"; a press shows 30 and focuses the 16th, and the next shows all 40, focuses the 31st and removes the button

#### Scenario: Short list
- **WHEN** a list has 15 items or fewer
- **THEN** every item is shown and there is no Show more button

#### Scenario: New search
- **WHEN** the passenger has pressed Show more on the stop list and searches again
- **THEN** the results start again from the first 15

### Requirement: Search on every list
The web application SHALL offer a search form above each list of the Show more requirement, applied on submit, that stays under the top bar while the page scrolls; the stop list keeps core's name search, the others are searched in the browser ignoring case, accents and word order and SHALL say when nothing matches.
Implements: NFR-USA-01, NFR-USA-03, NFR-USA-04

#### Scenario: Searching a list
- **WHEN** a user types "praca santos" in the lines search and submits
- **THEN** only the lines whose code or name holds both words are listed, "Praça do Comércio - Santos" among them, from the first step

#### Scenario: Nothing matches
- **WHEN** a search matches no item of a list that has items
- **THEN** the list is replaced by "Nothing matches your search.", announced as a status

#### Scenario: Form stays in view
- **WHEN** the user scrolls down a long list
- **THEN** the search form stays visible directly under the top bar, whatever the top bar's height

### Requirement: Logo in the top bar and notice in the page footer
The web application SHALL show the project's logo in the top bar and as the browser tab's icon, in its version for the theme in use, centred on phone screens, smaller once the user scrolls down and full size again when they scroll up, and SHALL end every screen with a page footer holding only the logo's notice.
Implements: NFR-USA-01, NFR-USA-03, NFR-USA-04

#### Scenario: Logo follows the theme
- **WHEN** the theme in use changes between light and dark
- **THEN** the top bar shows the logo's version for that theme, as one image named "MetroIsJustABus" linking home

#### Scenario: Tab icon follows the theme
- **WHEN** the theme in use changes between light and dark, by a choice in the menu or by the system setting
- **THEN** the browser tab's icon becomes the logo's version for that theme

#### Scenario: Logo centred on phones
- **WHEN** a user opens any screen on a phone-sized viewport
- **THEN** the logo is centred in the top bar, the bell or Sign in on its left and the menu on its right, without overlap

#### Scenario: Logo shrinks on scroll down
- **WHEN** the user scrolls down 32 px or more
- **THEN** the logo shrinks, and it returns to full size after scrolling up 32 px or reaching the top, without flickering at the end of a short page

#### Scenario: Notice in the footer
- **WHEN** anyone opens any screen
- **THEN** the page footer, at the bottom of the page, states in the chosen language that this is an academic project at the University of Coimbra and not a real transport service, that the logo and graphics are AI-generated, and that the design is a parody not affiliated with or endorsed by Metro Mondego

### Requirement: Staff area layout
The web application SHALL show staff a grid of the staff screens, the current one highlighted and kept under the top bar, on phones only while scrolling up, and on each screen its title above its blocks, forms centred with their buttons on the right, and lists as tables of rows of one height whose buttons sit on the right and whose edit forms open under their row, one at a time.
Implements: NFR-USA-01, NFR-USA-03

#### Scenario: Staff opens a screen
- **WHEN** a staff member opens a staff screen from the grid
- **THEN** its tile is highlighted and its title is shown above its first block

#### Scenario: Staff edits a row
- **WHEN** a staff member selects Edit on a row and then Edit on another
- **THEN** one edit form is shown, under the second row, and the other rows keep their height

#### Scenario: Staff scrolls a list on a wide screen
- **WHEN** a staff member scrolls a list on a wide screen
- **THEN** the grid and the list's search form stay under the top bar

#### Scenario: Staff reads a list on a phone
- **WHEN** a staff member opens a staff list on a phone
- **THEN** each row shows its name first, its state at the right edge of the same line, its values under them, and its buttons on its last line on the right

#### Scenario: Answer under the row
- **WHEN** a staff member deactivates a stop that is still in use from its row
- **THEN** the refusal is shown in a row right under that stop, and not above the list

#### Scenario: Staff picks a trip among many
- **WHEN** a line has more than 15 trips on the chosen day in the disruption form
- **THEN** 15 are listed with a Show more button, and a search by departure time narrows them without registering the disruption

#### Scenario: Long names shown whole
- **WHEN** a staff table lists a stop, line or account whose name is longer than its column
- **THEN** the whole name is shown, wrapping between words, and its row grows to fit it

#### Scenario: Staff scrolls a list on a phone
- **WHEN** a staff member scrolls down a list on a phone and then scrolls up
- **THEN** the grid slides away while scrolling down, leaving the search form under the top bar, and comes back under the top bar on scrolling up

### Requirement: Staff periods with either end open
The web application SHALL let staff pick the period of the validations, the ticket search, the audit trail and past activity with From and To day fields and optional Lisbon times, a day alone meaning its 00:00 for From and its end for To, and either end left open, with only From filled in when the screen opens.
Implements: FR-VAL-09, FR-TKT-10, FR-HIS-02, FR-HIS-03, NFR-DAT-03

#### Scenario: From day alone
- **WHEN** a staff member enters only 10 December in From on Validations and applies the filters
- **THEN** the validations from 10 December 00:00 Lisbon onwards are listed, with no end to the period

#### Scenario: Screen opens with From only
- **WHEN** a staff member opens Validations
- **THEN** From is today and To is empty, and the list shows today's validations onwards

#### Scenario: End before start
- **WHEN** To is earlier than From and the staff member applies the filters
- **THEN** a status says the end cannot be before the start, and nothing is read

### Requirement: Password fields that can be shown, typed twice at sign-up
The web application SHALL put a show button inside the password fields of sign-in, sign-up, the password change and a new staff account, and none in a repeat or confirmation field, and SHALL ask for the password twice at sign-up, sending nothing while they differ.
Implements: FR-ACC-01, NFR-USA-01, NFR-USA-03

#### Scenario: Password shown
- **WHEN** a user selects Show password in a password field
- **THEN** the field shows its text and the button reads as pressed, and selecting it again hides the text

#### Scenario: Passwords differ at sign-up
- **WHEN** a visitor signs up with a repeat that differs from the password
- **THEN** no account is requested and the form says the passwords differ
