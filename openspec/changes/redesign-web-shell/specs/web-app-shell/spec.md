## MODIFIED Requirements

### Requirement: Mobile-first responsive shell and area navigation
The web application SHALL render a mobile-first top bar whose app name links home, a primary navigation of Lines & Stops, Disruptions and Tickets shown as a bottom bar on phone screens, and an account area on the right, usable on phone and desktop screens without horizontal overflow.
Implements: NFR-USA-01

#### Scenario: Passenger navigates on mobile and desktop viewports
- **WHEN** a user opens the application on a phone-sized viewport or a desktop viewport and selects a link of the primary navigation
- **THEN** the layout adapts without horizontal overflow and renders the selected route view

#### Scenario: App name returns home
- **WHEN** a user selects the app name in the top bar
- **THEN** the home page is shown, and there is no separate Home link

#### Scenario: Staff area is separated from passenger navigation
- **WHEN** a user opens the staff area route
- **THEN** staff see the staff area, and a visitor or a passenger sees an access notice and no link to the staff area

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

## ADDED Requirements

### Requirement: Account menu in the top bar
The web application SHALL show a Sign in button to visitors and, to signed-in users, an avatar with their initials that opens a menu with Settings, Subscriptions for passengers, Staff operations for staff, the theme choice and Sign out, usable by keyboard.
Implements: FR-ACC-02, FR-ACC-03, NFR-USA-03

#### Scenario: Visitor sees Sign in
- **WHEN** a visitor opens any screen
- **THEN** the top bar shows a Sign in button that opens the account screen, and no avatar or menu

#### Scenario: Passenger opens the menu
- **WHEN** a signed-in passenger selects the avatar
- **THEN** a menu opens with Settings, Subscriptions, the theme choice and Sign out, and without Staff operations

#### Scenario: Staff opens the menu
- **WHEN** a signed-in staff member selects the avatar
- **THEN** the menu offers Settings, Staff operations, the theme choice and Sign out

#### Scenario: Menu closes by keyboard
- **WHEN** the menu is open and the user presses Escape
- **THEN** the menu closes and the focus returns to the avatar

#### Scenario: Menu closes on choice or outside press
- **WHEN** the user selects a menu item or presses outside the menu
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
The web application SHALL show a home page with quick actions to the lines, disruptions and tickets, the current disruptions, and for a signed-in passenger their usable tickets and followed lines, each block loading and failing on its own.
Implements: FR-INF-07, FR-TKT-06, FR-SUB-02, NFR-AVL-03, NFR-USA-02

#### Scenario: Visitor opens the home page
- **WHEN** a visitor opens the home page
- **THEN** it shows the welcome, the three quick actions and up to three current disruptions, active first, highlighted, and no tickets or followed lines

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
The web application SHALL offer a System status screen, linked from the footer and the staff area, showing each backend's health with its error code and correlation ID when unavailable, and a Check again action.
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
