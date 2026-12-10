# Design: Redesign the Web App Shell and Home Page

## Context

`App.tsx` renders the whole shell:

- a header with the app name, an area badge and the language buttons;
- one row of eight equal links (Home, Lines & Stops, Disruptions, Tickets, Subscriptions, Notifications, Account, and Staff for staff);
- under every screen, a degradation banner and a System status card.

The shell reads every backend's `/health` on load, and only on load. The home page is a card with two sentences. Colours are custom properties in `styles.css`, in one light theme around `#0f4c81`, with some hard-coded colours.

Notification now keeps a read state (#164, `add-notification-read-state`):

| Endpoint | Body | Answer |
|---|---|---|
| `GET /api/v1/notifications/unread-count` | none | `{unread}` |
| `POST /api/v1/notifications/read` | `{up_to}` | `{unread}`; idempotent, a future `up_to` counts as the present |
| each notification | | `read_at` |

Issue #162 sets the layout, the palette and the badge's behaviour. This design records how they are built and the choices the issue leaves open.

## Goals / Non-Goals

**Goals**

- A conventional top bar, account menu and notification bell, usable with mouse, touch and keyboard (NFR-USA-01, NFR-USA-03).
- A light and a dark theme from one set of tokens, each pair meeting WCAG 2.1 AA, with no flash of the wrong theme (NFR-USA-03).
- A home page whose blocks fail on their own, and a System status screen in place of the banner (NFR-AVL-03).
- The unread badge and the read state, with defined failure behaviour (FR-NOT-02, FR-NOT-06, NFR-COM-05).

**Non-Goals**

- Profile pictures (proposal, Out of Scope).
- Restyling the content of each section beyond the new tokens.
- Real-time updates of the badge. Polling every 60 s is enough for in-app notifications, and the project allows polling where push is not available (invariant 8).

## Decisions

### TD-001: One navigation element, top centre on wide screens and a bottom bar on phones

Implements: NFR-USA-01, NFR-USA-03

The top bar has three parts:

- the app name, a link home;
- the primary navigation, named "Primary navigation", with Lines & Stops, Disruptions and Tickets;
- the account area: the bell and the avatar, or Sign in.

Below 48 rem the same `<nav>` is fixed to the bottom of the screen as a bar of three equal targets, at least 44 px tall. The page gains bottom padding so the bar never covers content. Subscriptions, Notifications, Account and Staff leave the primary navigation: they are reached from the bell and the account menu.

The area badge ("Passenger" or "Staff Operations") goes: the staff area has its own heading and navigation.

Alternatives:

- **A hamburger menu for the sections on phones.** Rejected. Three sections fit a bottom bar, which keeps them one tap away, as in Citymapper and Moovit.
- **Two navigation elements, one per layout.** Rejected. Screen readers would find two primary navigations, and the end-to-end tests would need to pick one.

### TD-002: The account menu is a disclosure, not an ARIA menu

Implements: FR-ACC-02, FR-ACC-03, NFR-USA-03

The avatar is a `<button aria-expanded aria-controls>` whose accessible name is "Account menu" with the display name. It opens a panel of links and buttons:

- Settings (`/account`, the profile and password);
- Subscriptions, for passengers only;
- Staff operations, for staff only;
- the theme choice (TD-005);
- Sign out.

The panel closes on Escape, on a choice, or on a pointer press outside it. Escape returns the focus to the avatar. Tab moves through the items in order.

Subscriptions is not offered to staff. The screen only tells staff it needs a passenger account, as the bell is not offered to staff either. The issue lists Subscriptions for everyone, so the reviewer confirms this.

The avatar shows the first letters of the first two words of the display name, in upper case, or the first letter of the email when the name has none. It is drawn in the brand colours: `--brand` with `--on-brand` text.

The initials work as a picture of the account, like an avatar image, so they are hidden from assistive technology, and the button is named by visually hidden text. A first version used `aria-label`, and axe reported `label-content-name-mismatch` (WCAG 2.5.3, Label in Name): the visible "AM" was not part of the name. Initials are not a text label, so they are treated as an image rather than added to the name, where a screen reader would spell them out before every use. The reviewer confirms this reading of 2.5.3.

Alternatives:

- **`role="menu"` with arrow-key focus.** Rejected. The WAI-ARIA Authoring Practices keep the menu role for application menus. Navigation links belong in a disclosure, which needs no roving focus and keeps links as links.
- **Gravatar or uploaded pictures.** Rejected. A Gravatar call is an external path the architecture does not allow, and it sends a hash of the email. Uploads need storage and GDPR work (NFR-SEC-06).

### TD-003: The unread count lives in one provider and is read on events and every 60 s while visible

Implements: FR-NOT-02, FR-NOT-06, NFR-SEC-01, NFR-COM-05, NFR-AVL-03

An `UnreadNotificationsProvider` holds the passenger's unread count, or `null` when it is unknown. It reads `GET /api/v1/notifications/unread-count`:

- when a passenger token appears, which covers app load and sign-in;
- when the window regains focus;
- when the document becomes visible;
- every 60 s while the document is visible.

It never reads for visitors or staff, and while the document is hidden it does not read.

- **Timeout and retries.** The read uses the client's consultation profile: a short timeout and one retry for a `GET`. Answers that arrive after the token changed are dropped.
- **Failure.** A `503`, a timeout or a network failure sets the count to `null`, which hides the badge. The bell stays a working link, and nothing else on the screen changes (NFR-AVL-03).
- **`401`.** The issue asks that a `401` ends the session, as ticketing's do. The subscriptions list keeps the session on a background `401` (`add-web-subscription-screens` TD-002). The badge follows the issue instead: the count is a passenger read like the ticket list, and a token that notification refuses would leave a badge that never works.

The bell is a link to `/notifications`, named "Notifications". When the count is above zero, the link holds the badge, which shows the count, or "9+" above nine. The badge is `aria-hidden`, and the link's `aria-label`, passed through a new `ariaLabel` prop of `NavLink`, reads "Notifications, 3 unread notifications", so a screen reader hears the exact count even above nine. At zero or `null` there is no badge and the name is "Notifications".

The provider also exposes `setUnread(n)`, which the notifications screen uses after marking notifications read (TD-004).

Alternatives:

- **Count from the loaded history in the browser.** Rejected by the issue. The browser sees only the first page, and the count must match across devices.
- **WebSockets or server-sent events.** Rejected. Notification has no push endpoint, and invariant 8 asks for polling or refresh where push is missing.
- **Poll while hidden.** Rejected. Hidden tabs would load notification for nothing.

### TD-004: The notifications screen marks what it shows as read, up to the newest `delivered_at`

Implements: FR-NOT-06, NFR-COM-05, NFR-COM-06

After the first page loads with at least one notification, the screen sends `POST /api/v1/notifications/read` with `up_to` set to the first item's `delivered_at`; the list is newest first. The same happens after Refresh.

- **Timeout and retries.** It uses notification's 1 s write timeout and is never retried by the client (`NOTIFICATION_WRITE_TIMEOUT_MS`). The call is idempotent, and the next visit sends it again.
- **Success.** The badge takes the `unread` the answer gives, which counts notifications delivered after `up_to`. The issue says the badge is set to 0; the answer is the same in the usual case and right in the rare case where one arrived meanwhile.
- **Failure.** The list stays as shown, with no error message, since the passenger asked to see notifications, not to mark them. The badge keeps its count until the next read.
- **`401`.** Ends the session, as TD-003. The history read on the same screen keeps the session on a `401` (`add-web-subscription-screens` TD-002), so one screen has two rules. The split is kept on purpose: issue #162 asks that the badge's calls end the session, and this change does not reopen the earlier decision for reads. In practice they agree when a token has really expired, because the badge's own read ends the session as soon as the app loads. Aligning the history read is left to the team, as a change to that earlier decision.

Unread notifications, those with `read_at` null in the page as read, are highlighted. They get a brand-coloured edge and an "Unread" tag, so the highlight does not depend on colour alone. The highlight stays for the visit, so the passenger can see what was new. Older pages are read after the marking and arrive read.

Alternatives:

- **Mark each notification read as it scrolls into view.** Rejected. One request per item, and the contract's "read up to" exists for this screen.
- **A Mark all as read button.** Rejected. The issue asks that opening the screen clears the badge.

### TD-005: Tokens per theme, chosen before first paint, with a test for contrast

Implements: NFR-USA-03

`styles.css` defines every colour once. Light-theme tokens are on `:root`, and dark-theme tokens on `:root[data-theme="dark"]`. No rule outside the token blocks names a colour.

The tokens follow the issue's table, with these additions the table does not cover:

| Token | Light | Dark | Why |
|---|---|---|---|
| `--input-border` | `#71717A` | `#8A8A93` | WCAG 1.4.11 asks 3:1 for an input's edge; the issue's `--border` (`#D4D4D8`, 1.5:1) stays for dividers |
| `--focus` | `#141513` | `#FCBD1B` | the issue puts the focus ring in `--brand`, but yellow on white is 1.7:1; near-black is 18:1 |
| `--ok-*`, `--warn-*`, `--planned-*` | as now | new dark values | status colours need dark values with the same contrast |
| `--danger-solid`, `--on-danger` | `#B3261E`, `#FFFFFF` | the same | `--danger` is a text colour and turns light red in the dark theme; the filled danger button needs a red that keeps white text at 4.5:1 in both |
| `--on-badge` | `#FFFFFF` | the same | the text on the unread badge (`--badge`), named so its contrast is tested like every other pair |
| `--shadow` | 15% near-black | 50% black | the account menu's panel needs a shadow that still shows on the dark page |

Each theme sets `color-scheme`, so form controls and scroll bars follow.

`ThemeProvider` keeps the choice, `light`, `dark` or `system`, in `localStorage` under `mijab.theme`, with `system` the default. It resolves the choice to `data-theme` on `<html>`, and follows `prefers-color-scheme` changes while the choice is `system`.

A small classic script, `web/public/theme-init.js`, loaded without `async` or `defer` in the `<head>` of `index.html`, does the same resolution before the body is parsed, so the page never paints in the wrong theme. It is guarded by `try`, so a blocked `localStorage` or an unknown value falls back to the system setting. It is a file rather than inline code so a unit test can run it as the browser does, and so a later content-security policy without `unsafe-inline` keeps working.

`palette.test.ts` reads the two token blocks from `styles.css` and checks each pair the app uses:

- text on page, surface and status backgrounds: at least 4.5:1;
- the input edge and the focus ring on page and surface: at least 3:1.

A new token or pair without a check fails review, not the test, so the pairs are listed in the test where reviewers see them.

Alternatives:

- **Only `@media (prefers-color-scheme)`.** Rejected. The issue asks for a stored choice that can differ from the system.
- **Apply the theme in React.** Rejected. React runs after the first paint, so a dark-mode user would see a white flash.
- **Inline script in `index.html`.** Rejected. It cannot be tested on its own, and it would need `unsafe-inline` under a future content-security policy.
- **Contrast only from axe.** Rejected as the only check. axe tests the rendered screens of the end-to-end run, not every token, and only where a pair appears. The unit test catches a bad token at once.

### TD-006: Home page blocks read their own backend and fail on their own

Implements: FR-INF-07, FR-TKT-06, FR-SUB-02, NFR-AVL-03, NFR-USA-02

The home page shows:

- a hero with a welcome and three quick actions: Find a line or stop (`/lines`), See disruptions (`/disruptions`), Buy a ticket (`/tickets`);
- **Disruptions now** from core's disruption list: up to three current disruptions, active ones first, each highlighted as on the Disruptions screen, with a link to all;
- for a signed-in passenger, **My tickets** from ticketing: up to three tickets that can still be used, with their journeys left and a link to all. A ticket can be used when it is issued, has journeys left, and its `valid_until` has not passed by the injected clock; one whose window has ended is left out, even while ticketing still reports it `issued`;
- for a signed-in passenger, **Lines you follow** from the shared subscriptions list: the active line subscriptions, with the line code and name from core and a link to each line.

Each block has its own loading state, and its own error notice with the correlation id and a retry. A block failing leaves the others and the quick actions working. The page heading stays "Welcome to MetroIsJustABus", so the production smoke keeps its anchor.

The reads use the clients the screens already use, with their timeouts and retries. Nothing new is sent to any backend.

Alternatives:

- **One home endpoint aggregating the three backends.** Rejected. Web is the only component allowed to call all three, and an aggregate would fail as a whole.
- **Show departures near the passenger.** Rejected. Location and maps are out of scope.

### TD-007: The System status screen replaces the shell's banner and card

Implements: NFR-AVL-03

`/status` shows each backend's health with its error code and correlation id when degraded, and a Check again action. It reads `/health` when opened and on Check again.

- It is linked from the footer for everyone, and from the staff area's menu.
- The shell no longer reads health on every load, so a backend's outage shows only in the screens that need it, each with its own notice and retry, as they do now.

This changes the `web-app-shell` requirement "Per-backend graceful degradation". The degraded notice moves from the shell to each screen and to `/status`. The isolation it requires is unchanged.

Alternatives:

- **Keep a smaller banner.** Rejected by the issue. A banner on every screen warns about backends the screen does not use.

### TD-008: The footer holds the language, the theme and the status link

Implements: NFR-USA-04, NFR-USA-03, NFR-AVL-03

Visitors have no account menu. The footer is the one place every user reaches, so it holds:

- the language choice (English, Português) as two toggle buttons, as now;
- the theme choice as three toggle buttons, the same control as in the account menu;
- the System status link.

The account menu repeats the theme choice, as the issue asks, through the same provider.

Alternatives:

- **Language in the account menu only.** Rejected. Visitors could not switch language.

### TD-009: The end-to-end tests follow the new navigation and check both themes

Implements: NFR-USA-03, NFR-USA-01

- `goTo` keeps using "Primary navigation" for the three sections.
- New helpers open the account menu for Settings, Subscriptions and Staff operations, and follow the bell for Notifications.
- The axe checks run each screen list twice, with `colorScheme: "light"` and `"dark"` emulated, and add `/status`.
- The production smoke checks the welcome heading and the quick actions.

Alternatives:

- **Set the theme through `localStorage` in the tests.** Rejected. Emulating the colour scheme exercises the default `system` path that most visitors get.

## Cross-component interactions

| Interaction | Sync / async | Contract | Timeout and retries | Dependency down | Duplicates | Consistency |
|---|---|---|---|---|---|---|
| Web reads the unread count | synchronous REST: the badge needs the current value | `notification-v1.yaml` `getUnreadNotificationCount` | consultation `GET` profile, one retry; then every 60 s while visible | count `null`, badge hidden, bell still a link | read-only | the next read corrects the badge |
| Web marks notifications read | synchronous REST: the answer sets the badge | `notification-v1.yaml` `markNotificationsRead` | 1 s, no client retry | list shown, badge unchanged, sent again on the next visit | idempotent by contract | notification is the only owner of `read_at` |
| Home page reads disruptions, tickets, subscriptions, lines | synchronous REST, as their screens | `core-v1.yaml`, `ticketing-v1.yaml`, `notification-v1.yaml` | each client's consultation profile | that block's notice and retry | read-only | none needed |
| System status reads `/health` | synchronous REST | each service's health endpoint | consultation profile | the service shown as unavailable | read-only | none needed |

No data, migration or retention change: the theme choice is a browser preference in `localStorage`, holds no personal data, and is removed by clearing site data.

## Risks / Trade-offs

- **Wide change to `styles.css`.** Every colour moves to tokens. Screens can regress visually without failing a test. Mitigation: axe in both themes on the main screens (TD-009), and a review of screenshots of each screen in both themes in `review.md`.
- **A `401` from the badge signs the passenger out** (TD-003). If notification's token check breaks, passengers are signed out within 60 s. That is visible quickly in the end-to-end run, and it is what the issue asks.
- **Polling load.** One count read per visible passenger tab per minute reads one index range (contract, TD-006 of #164).

## Rollback

Web-only change with no data. Rolling back is redeploying the previous web image. The `mijab.theme` key left in browsers is ignored by the old version.
