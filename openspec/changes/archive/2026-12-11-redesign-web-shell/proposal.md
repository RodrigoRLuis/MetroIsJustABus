# Proposal

## Why

Issue #162 asks for a conventional, polished web app. The app works, but its shell is a row of equal buttons: Home, every passenger section, Account and Staff sit side by side, and a system status card and a degradation banner sit on every screen. It does not look or behave like the transport apps passengers know, the home page is one card of text, and the unread notifications that notification now counts (#164) are shown nowhere.

After a first version, the product owner tried it on a local stack: the footer's language and theme were hard to reach under long lists, the theme sat in two places, Lines & Stops showed both long lists on one page, and ticket cards and the stop search were misaligned. This change includes those corrections.

Requirements: FR-INF-01 (Must), FR-INF-03 (Must), FR-TKT-02 (Must), FR-TKT-03 (Must), NFR-USA-01 (Must), NFR-USA-03 (Could), NFR-USA-04 (Could), NFR-AVL-03 (Should), NFR-USA-02 (Should), FR-NOT-02 (Must), FR-NOT-06 (Should), FR-ACC-02 (Must), FR-ACC-03 (Must), FR-INF-07 (Must), FR-TKT-06 (Must), FR-SUB-02 (Must), NFR-SEC-01 (Must), NFR-COM-05 (Must), FR-ACC-01 (Must), FR-VAL-09 (Must), FR-TKT-10 (Should), FR-HIS-02 (Should), FR-HIS-03 (Should), NFR-DAT-03 (Must), FR-DIS-01 (Must), FR-OCC-04 (Must)

## What Changes

- **Top bar.** The app name on the left links home, and the Home button goes. Lines & Stops, Disruptions and Tickets are centred on wide screens and become a bottom bar on phones.
- **Top bar menu** on the right, for everyone:
  - **Signed out:** a Sign in button, and a gear to its right.
  - **Signed in:** a round avatar with the display name's initials in place of both.
  - The gear and the avatar open one menu with the language, the colour theme and System status. Signed in, it also has Settings (the Account screen), Subscriptions for passengers, Staff operations for staff, and Sign out.
  - The menu closes on Escape, on a link, or on a click outside, and Escape returns the focus to its button.
- **Notification bell** for passengers, left of the avatar.
  - It opens the notifications screen and shows the unread count from notification's `GET /api/v1/notifications/unread-count` in a red badge, "9+" above nine, hidden at zero.
  - The count is read on load, after sign-in, when the tab regains focus, and every 60 s while the tab is visible.
  - A failed read hides the badge, and a `401` ends the session.
- **Read state on the notifications screen.** Unread notifications are highlighted. Opening the screen marks everything shown as read with `POST /api/v1/notifications/read` up to the newest `delivered_at`, and the badge takes the count it answers.
- **System status.** The degradation banner and the status card leave the shell. A System status screen at `/status` shows each backend's health, linked from the top bar menu and the staff area. Each screen keeps its own error notice with a retry.
- **Home page.** A hero with quick actions (find a line or stop, see disruptions, buy a ticket), every disruption in effect in a list that scrolls past the third, and, for a signed-in passenger, their usable tickets and followed lines. Each block loads and fails on its own.
- **Colours and themes.**
  - The palette comes from the yellow of the Metro Mondego logo (`#FCBD1B` on `#141513`), defined once as CSS custom properties for a light and a dark theme. Metro Mondego's own name, logo and imagery are not used.
  - The theme follows the system by default. Light, Dark or System can be chosen in the top bar menu, and the choice is kept in the browser.
  - A small blocking script loaded in the `<head>` applies the theme before the first paint.
  - A unit test checks every text and control colour pair of both themes against WCAG 2.1 AA.
- **No settings in the footer.** The language switch, theme choice and System status link are in the top bar menu, reached without scrolling. The footer holds only the logo's notice.
- **Tabs.** Lines & Stops has Lines (`/lines`) and Stops (`/stops`); Tickets has Buy tickets (`/tickets`) and My tickets (`/tickets/mine`). The tabs span the content column in two joined halves. The home page's quick actions carry their section's icon, and Buy a ticket opens Buy tickets.
- **Show more and search.** Lists that their backend sends whole show 15 items, then a centred Show more button that adds 15 and moves the focus to the first new item: lines, stops, disruptions, ticket types, the passenger's tickets, subscriptions, and the staff lists of stops, lines, ticket types, schedules and trips. Each has a search form that stays under the top bar as the page scrolls. The line list is a table with headings, and the line search runs in the browser like the others.
- **Button placement.** Save profile, Delete my account, Sign out, Save preferences, Save windows and Refresh sit on the right; Add a window and Check again are centred. The links to the disruptions above the lines and to the notifications on Subscriptions go.
- **Logo.** The owner's AI-generated parody logo ("m is just a bus"), in a light and a dark version, replaces the app name in the top bar. It is centred on phones, and smaller once the user scrolls down. A page footer on every screen holds the owner's notice: an academic project at the University of Coimbra, not a real transport service; the logo AI-generated; and the design a parody not affiliated with or endorsed by Metro Mondego.
- **Tickets screen.** Ticket cards show the title and details on the left and the Buy or Board button on the right, centred. A visitor sees Buy on each type, which opens the sign-in screen; on My tickets the "Sign in" of the sentence is the link. The stop search button sits on the input's line, and the gear is centred in its circle.
- **Staff area, second review.** Names, stops and emails show whole in the staff tables, wrapping rather than cut off. The staff periods (validations, ticket search, audit trail, past activity) use the Disruptions screen's From and To: a day alone is enough, times are optional, and either end may stay open; only From is filled in at first. The ticket search answers in a table. The audit trail shows the saved result under the IDs, Past activity's trip figures form a grid, and Occupancy's column is "Date". The compact disruption note on lines and stops says Delayed, Cancelled or Diverted.
- **Passwords.** Sign-up asks for the password twice. The password fields of sign-in, sign-up, the password change and a new staff account have a button inside the box that shows the password; the repeat and confirmation fields do not. A wrong current password in the password change clears only that field and keeps the new password and its confirmation.
- **Portuguese.** Ticket is "bilhete", staff "equipa", search "Procurar", the passenger is addressed as "si", and titles are in sentence case.
- **Tab icon.** The browser tab shows the logo, in its version for the theme in use, following the menu's choice.
- **Staff area, third look.** The disruption form's trips are searched and shown in steps; on phones each row has its state at the right of its first line and its buttons last; every "name: count" figure is a grid of counts.
- **End-to-end tests** from #62 follow the new navigation, press Show more to reach this run's line and ticket type, run axe in both themes, on the System status screen, the Stops tab and the open gear menu, and the production smoke follows the new home page.

## Out of Scope

- Profile pictures. Core stores no images, and an upload would bring storage and GDPR work (NFR-SEC-06). The avatar shows initials.
- Marking a single notification read from another screen. No screen opens one notification today.
- New screens or behaviour for the sections themselves, beyond the tabs, Show more, the searches, the lines table and the ticket card fixes above. Their content keeps its layout and only takes the new colours.
- Server paging or search parameters for lists sent whole. The lists are tens of items, and either would change core, ticketing and notification contracts.
- A free-text "line affected" field for disruptions. Disruptions already carry their lines, stops and trips as structured scope, and the badges on those screens come from it.
- Icon fonts or icon libraries. The few icons (bell, menu) are inline SVG with text labels.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `web-app-shell`:
  - changes "Mobile-first responsive shell and area navigation" and "Per-backend graceful degradation";
  - adds the top bar menu, the colour themes, the home page, the System status screen and long lists shown in steps (NFR-USA-01, NFR-USA-03, NFR-AVL-03, FR-ACC-02, FR-ACC-03, FR-INF-07, FR-TKT-06, FR-SUB-02);
  - adds the staff area layout, the staff periods and the password fields (FR-ACC-01, FR-VAL-09, FR-TKT-10, FR-HIS-02, FR-HIS-03, NFR-DAT-03).
- `passenger-information`: adds the Lines and Stops tabs (FR-INF-01, FR-INF-03).
- `ticketing`: changes "Passenger web purchase with simulated payment and safe retries" so a visitor's Buy opens the sign-in screen (FR-TKT-03).
- `notifications`: adds the unread badge and the read state on the passenger's notifications screen (FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05).
- `accounts`: changes "Accounts change their password in the web application" so a wrong current password clears only that field (FR-ACC-03).

## Impact

- **Owning component**: `web` (`web/src/`, `web/index.html`, `web/public/theme-init.js`, `web/e2e/`).
- **Other components**: none changed. Web reads notification's unread count and marks notifications read through the endpoints #164 added, and reads core, ticketing and notification as before.
- **Contracts**: consumes `contracts/openapi/notification-v1.yaml` (`getUnreadNotificationCount`, `markNotificationsRead`, `read_at`), `core-v1.yaml` (disruptions, lines) and `ticketing-v1.yaml` (own tickets). No contract change.
- **Events and migrations**: none.
- **Tests**: component tests for the top bar, top bar menu, bell, themes, home page, System status screen, Lines and Stops tabs, Show more and the visitor's Buy; a palette contrast unit test; the existing shell, i18n and notifications tests updated; the end-to-end journeys, axe checks and production smoke updated.
- **Deployment / configuration**: `web/Dockerfile` also copies `web/public/`, so the image serves `theme-init.js`. No new variable, port or service.
- **Documentation**: none beyond this change.
