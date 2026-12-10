# Proposal

## Why

Issue #162 asks for a conventional, polished web app. The app works, but its shell is a row of equal buttons: Home, every passenger section, Account and Staff sit side by side, and a system status card and a degradation banner sit on every screen. It does not look or behave like the transport apps passengers know, the home page is one card of text, and the unread notifications that notification now counts (#164) are shown nowhere.

Requirements: NFR-USA-01 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could), NFR-AVL-03 (Should), NFR-USA-02 (Should), FR-NOT-02 (Must), FR-NOT-06 (Should), FR-ACC-02 (Must), FR-ACC-03 (Must), FR-INF-07 (Must), FR-TKT-06 (Must), FR-SUB-02 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must)

## What Changes

- **Top bar.** The app name on the left links home, and the Home button goes. Lines & Stops, Disruptions and Tickets are centred on wide screens and become a bottom bar on phones.
- **Account control** on the right:
  - **Signed out:** a Sign in button.
  - **Signed in:** a round avatar with the display name's initials. It opens a menu with Settings (the Account screen), Subscriptions for passengers, Staff operations for staff, the colour theme, and Sign out.
  - The menu closes on Escape, on a choice, or on a click outside, and the focus returns to the avatar.
- **Notification bell** for passengers, left of the avatar.
  - It opens the notifications screen and shows the unread count from notification's `GET /api/v1/notifications/unread-count` in a red badge, "9+" above nine, hidden at zero.
  - The count is read on load, after sign-in, when the tab regains focus, and every 60 s while the tab is visible.
  - A failed read hides the badge, and a `401` ends the session.
- **Read state on the notifications screen.** Unread notifications are highlighted. Opening the screen marks everything shown as read with `POST /api/v1/notifications/read` up to the newest `delivered_at`, and the badge takes the count it answers.
- **System status.** The degradation banner and the status card leave the shell. A System status screen at `/status` shows each backend's health, linked from the footer and the staff area. Each screen keeps its own error notice with a retry.
- **Home page.** A hero with quick actions (find a line or stop, see disruptions, buy a ticket), the current disruptions, and, for a signed-in passenger, their usable tickets and followed lines. Each block loads and fails on its own.
- **Colours and themes.**
  - The palette comes from the yellow of the Metro Mondego logo (`#FCBD1B` on `#141513`), defined once as CSS custom properties for a light and a dark theme. No logo, name or imagery of Metro Mondego is used.
  - The theme follows the system by default. Light, Dark or System can be chosen in the account menu and the footer, and the choice is kept in the browser.
  - A small blocking script loaded in the `<head>` applies the theme before the first paint.
  - A unit test checks every text and control colour pair of both themes against WCAG 2.1 AA.
- **Footer** with the language switch, the theme choice and the System status link, for visitors as well.
- **End-to-end tests** from #62 follow the new navigation, run axe in both themes and on the System status screen, and the production smoke follows the new home page.

## Out of Scope

- Profile pictures. Core stores no images, and an upload would bring storage and GDPR work (NFR-SEC-06). The avatar shows initials.
- Marking a single notification read from another screen. No screen opens one notification today.
- New screens or behaviour for the sections themselves. Their content keeps its layout and only takes the new colours.
- Icon fonts or icon libraries. The few icons (bell, menu) are inline SVG with text labels.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `web-app-shell`:
  - changes "Mobile-first responsive shell and area navigation" and "Per-backend graceful degradation";
  - adds the account menu, the colour themes, the home page and the System status screen (NFR-USA-01, NFR-USA-03, NFR-AVL-03, FR-ACC-02, FR-ACC-03, FR-INF-07, FR-TKT-06, FR-SUB-02).
- `notifications`: adds the unread badge and the read state on the passenger's notifications screen (FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05).

## Impact

- **Owning component**: `web` (`web/src/`, `web/index.html`, `web/public/theme-init.js`, `web/e2e/`).
- **Other components**: none changed. Web reads notification's unread count and marks notifications read through the endpoints #164 added, and reads core, ticketing and notification as before.
- **Contracts**: consumes `contracts/openapi/notification-v1.yaml` (`getUnreadNotificationCount`, `markNotificationsRead`, `read_at`), `core-v1.yaml` (disruptions, lines) and `ticketing-v1.yaml` (own tickets). No contract change.
- **Events and migrations**: none.
- **Tests**: component tests for the top bar, account menu, bell, themes, home page and System status screen; a palette contrast unit test; the existing shell, i18n and notifications tests updated; the end-to-end journeys, axe checks and production smoke updated.
- **Deployment / configuration**: `web/Dockerfile` also copies `web/public/`, so the image serves `theme-init.js`. No new variable, port or service.
- **Documentation**: none beyond this change.
