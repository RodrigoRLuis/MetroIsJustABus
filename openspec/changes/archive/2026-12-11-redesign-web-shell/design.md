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

The product owner reviewed a first version on a local stack and asked for changes, which this design includes:

- The footer was hard to reach under long lists, and the theme choice was in both the footer and the account menu. The footer goes; the language, the theme and System status move to a menu in the top bar for everyone (TD-002, TD-008).
- Lines & Stops gets one tab per list (TD-010), and long lists get a Show more button (TD-011).
- On the tickets screen, the Buy button sat beside the details, the title sat beside the details, and the stop search button sat above the input's line. A visitor saw no Buy at all (TD-012).
- The owner made a parody logo with an AI image tool and asked for it in the app, with a disclaimer (TD-013).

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
- the account area: for a passenger, the bell; then, for a visitor, Sign in and a gear, or, once signed in, the avatar. The gear and the avatar open the same menu (TD-002).

Below 48 rem the same `<nav>` is fixed to the bottom of the screen as a bar of three equal targets, at least 44 px tall. The page gains bottom padding so the bar never covers content. Subscriptions, Notifications, Account and Staff leave the primary navigation: they are reached from the bell and the account menu.

The area badge ("Passenger" or "Staff Operations") goes: the staff area has its own heading and navigation.

Alternatives:

- **A hamburger menu for the sections on phones.** Rejected. Three sections fit a bottom bar, which keeps them one tap away, as in Citymapper and Moovit.
- **Two navigation elements, one per layout.** Rejected. Screen readers would find two primary navigations, and the end-to-end tests would need to pick one.

### TD-002: One top bar menu for everyone, a disclosure rather than an ARIA menu

Implements: FR-ACC-02, FR-ACC-03, NFR-USA-03, NFR-USA-04, NFR-AVL-03

The menu button is a `<button aria-expanded aria-controls>` at the end of the top bar:

- **Visitor:** a gear, named "Menu", to the right of the Sign in button. Sign in stays a button of its own, the one action a visitor looks for, as the owner asked.
- **Signed in:** the avatar, named "Account menu" with the display name.

It opens one panel of links and buttons, in this order:

| Item | Visitor | Passenger | Staff |
|---|---|---|---|
| The account's name and email | | yes | yes |
| Settings (`/account`, the profile and password) | | yes | yes |
| Subscriptions | | yes | |
| Staff operations | | | yes |
| Language (TD-008) | yes | yes | yes |
| Theme (TD-005, TD-008) | yes | yes | yes |
| System status (TD-007) | yes | yes | yes |
| Sign out | | yes | yes |

The panel closes on Escape, on a link, or on a pointer press outside it; the language and theme buttons leave it open, so the effect is seen. Escape returns the focus to the menu button when the focus was inside the menu. Tab moves through the items in order.

Subscriptions is not offered to staff. The screen only tells staff it needs a passenger account, as the bell is not offered to staff either. The issue lists Subscriptions for everyone, so the reviewer confirms this.

The avatar shows the first letters of the first two words of the display name, in upper case, or the first letter of the email when the name has none. It is drawn in the brand colours: `--brand` with `--on-brand` text.

The initials and the gear work as pictures, like an avatar image, so they are hidden from assistive technology, and the button is named by visually hidden text. The gear is drawn in the surface colours with a border, quieter than the brand-coloured Sign in beside it. A first version used `aria-label`, and axe reported `label-content-name-mismatch` (WCAG 2.5.3, Label in Name): the visible "AM" was not part of the name. Initials are not a text label, so they are treated as an image rather than added to the name, where a screen reader would spell them out before every use. The reviewer confirms this reading of 2.5.3.

Alternatives:

- **`role="menu"` with arrow-key focus.** Rejected. The WAI-ARIA Authoring Practices keep the menu role for application menus. Navigation links belong in a disclosure, which needs no roving focus and keeps links as links.
- **Gravatar or uploaded pictures.** Rejected. A Gravatar call is an external path the architecture does not allow, and it sends a hash of the email. Uploads need storage and GDPR work (NFR-SEC-06).
- **Sign in inside the gear menu only.** The owner's first sketch. Rejected after trying it: the one thing a visitor comes to the account area for would be a click deeper, behind an icon.
- **A separate settings menu next to the avatar.** Rejected. Two round buttons side by side, and the signed-in user would need to know which holds the theme.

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
- **Disruptions in effect** from core's disruption list: every active disruption, by start, each highlighted as on the Disruptions screen, with a link to all. Planned ones are on the Disruptions screen. With more than three, the list is as tall as the first three plus 40 px of the fourth, which shows there is more where the system hides scroll bars, and scrolls inside the block. The height is measured from the fourth item's position and measured again when the list resizes. A list that scrolls is a Tab stop named "Disruptions in effect, N in all: scroll for more", so a keyboard user can scroll it (WCAG 2.1.1); a shorter one is not;
- for a signed-in passenger, **My tickets** from ticketing: up to three tickets that can still be used, with their journeys left and a link to all. A ticket can be used when it is issued, has journeys left, and its `valid_until` has not passed by the injected clock; one whose window has ended is left out, even while ticketing still reports it `issued`;
- for a signed-in passenger, **Lines you follow** from the shared subscriptions list: the active line subscriptions, with the line code and name from core and a link to each line.

Each block has its own loading state, and its own error notice with the correlation id and a retry. A block failing leaves the others and the quick actions working. The page heading stays "Welcome to MetroIsJustABus", so the production smoke keeps its anchor.

The reads use the clients the screens already use, with their timeouts and retries. Nothing new is sent to any backend.

On wide screens the blocks sit in two columns. A block alone on the last row, as a visitor's disruptions or a passenger's followed lines, spans both columns rather than leaving half the row empty, as the owner asked.

Alternatives:

- **One home endpoint aggregating the three backends.** Rejected. Web is the only component allowed to call all three, and an aggregate would fail as a whole.
- **Show departures near the passenger.** Rejected. Location and maps are out of scope.
- **Up to three current disruptions, active then planned.** The first version. Replaced at the owner's request: the block left out disruptions in effect once there were more than three, and its title now says it shows those in effect.

### TD-007: The System status screen replaces the shell's banner and card

Implements: NFR-AVL-03

`/status` shows each backend's health with its error code and correlation id when degraded, and a Check again action. It reads `/health` when opened and on Check again.

- It is linked from the top bar menu for everyone (TD-002), and from the staff area's menu.
- The shell no longer reads health on every load, so a backend's outage shows only in the screens that need it, each with its own notice and retry, as they do now.

This changes the `web-app-shell` requirement "Per-backend graceful degradation". The degraded notice moves from the shell to each screen and to `/status`. The isolation it requires is unchanged.

Alternatives:

- **Keep a smaller banner.** Rejected by the issue. A banner on every screen warns about backends the screen does not use.

### TD-008: The top bar menu holds the language, the theme and the status link, not the footer

Implements: NFR-USA-04, NFR-USA-03, NFR-AVL-03

The language choice (EN, PT) and the theme choice (Light, Dark, System) are toggle-button groups named "Language" and "Theme", with `aria-pressed`. System status is a link. All three are in the top bar menu for every user (TD-002), so they are reached from any screen without scrolling. The page footer holds only the logo's notice (TD-013), no setting.

The first version had a footer with the three, and the account menu repeated the theme. The owner found the footer hard to reach under long lists and the repeat confusing, so each control is now in one place.

Alternatives:

- **A footer fixed to the bottom on wide screens, none on phones.** Rejected. It takes height on every screen for controls used rarely, and phones would still need them somewhere: the bottom bar already holds the three sections.
- **Language in the signed-in menu only.** Rejected. Visitors could not switch language.

### TD-009: The end-to-end tests follow the new navigation and check both themes

Implements: NFR-USA-03, NFR-USA-01

- `goTo` keeps using "Primary navigation" for the three sections.
- New helpers open the account menu for Settings, Subscriptions and Staff operations, and follow the bell for Notifications.
- `revealInList` presses Show more (TD-011) until this run's line or ticket type shows. The development stack keeps earlier runs' lines and types, so they may be past the first step. The keyboard purchase presses Show more with Enter.
- The axe checks run each screen list twice, with `colorScheme: "light"` and `"dark"` emulated, and add `/status`, `/stops` and the open gear menu.
- The production smoke checks the welcome heading and the quick actions.

Alternatives:

- **Set the theme through `localStorage` in the tests.** Rejected. Emulating the colour scheme exercises the default `system` path that most visitors get.

### TD-010: Lines and Stops, and Buy tickets and My tickets, are tabs with their own addresses

Implements: FR-INF-01, FR-INF-03, FR-TKT-02, FR-TKT-06, NFR-USA-01

Two screens show one list at a time under a row of tab links (`SubTabs`, `web/src/shell/SubTabs.tsx`):

| Screen | Tabs | Navigation name |
|---|---|---|
| Lines & Stops | Lines (`/lines`), Stops (`/stops`) | "Lines or stops" |
| Tickets | Buy tickets (`/tickets`), My tickets (`/tickets/mine`) | "Buy or see tickets" |

- The tabs sit at the top of the screen and span the content column in equal halves, joined in the middle, with square-ish corners, as the owner asked. Only the open tab is filled with the brand colour and underlined, with `aria-current="page"`: tabs match their address exactly, as `/tickets/mine` begins with `/tickets`. The primary navigation's section stays highlighted on both tabs and on detail pages.
- Only the open tab's list is read on Lines & Stops: stops load on `/stops`. On Tickets, the purchase and boarding state lives in the page above both tabs, so a purchase's outcome survives a switch; the passenger's tickets are read on both tabs, as the purchase reloads them.
- `/tickets` is Buy tickets, so the home page's Buy a ticket and the primary navigation's Tickets open it. My tickets asks a visitor to sign in and tells staff that only passenger accounts have tickets, and reads nothing for them.
- The Lines tab is a table with the headings Code, Line and Disruptions: the code is the row header, the line's name is the link, and the disruption note has its own column, so the links and notes line up. The code and disruption columns are only as wide as their content, and the name takes the rest. The "See all disruptions" link above the tabs goes: the primary navigation has Disruptions.
- The Stops tab is the same table with the headings Stop and Disruptions, the stop's name as row header and link. A stop's note holds its own disruptions and those of every line serving it, as a cancelled or delayed line affects each of its stops: the tab reads the lines, whose stop sequences give the lines at each stop. The first version showed only disruptions naming the stop, so on a network whose disruptions name lines no stop showed one, which the owner found wrong. Without the lines, a stop shows its own disruptions only.
- In both tables the note is `DisruptionBadge`'s `compact` form: the column heading says it is a disruption, so an active one names its types alone ("Diversion, Delay") and a planned one starts with "Planned:". The text, not the colour alone, still tells them apart (WCAG 1.4.1). The other screens keep "Disruption:" and "Planned disruption:", as their badges sit beside headings and links.
- Every row is 60 px high, as the owner asked: a name keeps to two lines and ends in "…" past them, with its whole text as the link's name and as a tooltip, and a note keeps to one line.

Alternatives:

- **ARIA tabs (`role="tablist"`) switching panels in place.** Rejected. Each list then has no address: a link or the back button cannot reach the stop list, and ARIA tabs need arrow-key focus handling that links do not.
- **One page with both lists.** The first version. Rejected by the owner: the stop list sat below every line, and My tickets sat below every ticket type.
- **Pill-shaped tabs inside the card.** The second version. Replaced at the owner's request with the joined halves, which read as tabs rather than buttons.

### TD-011: Lists the server sends whole show 15 items, then Show more

Implements: NFR-USA-01, NFR-USA-03

`useShowMore` (`web/src/shell/ShowMore.tsx`) shows the first 15 items and a "Show more (N left)" button centred under the list while items remain. Each press adds 15 and moves the focus to the first item it revealed, which takes `tabindex="-1"`, so a keyboard or screen reader user carries on from there and the focus is not lost when the last press removes the button. A new search starts again from 15. Its ref is a callback that takes any element whose children are the items, a list or the lines table's body. The first version used steps of 20; the owner asked for 15.

It applies to the lists whose endpoint answers in full: lines, stops and current disruptions; ticket types and the passenger's tickets; subscriptions; and the staff lists of stops, lines, ticket types, schedules and trips. Lists the server already pages with a cursor (notifications, audit trail, staff tickets, staff disruptions, activity) keep their own Load more.

Alternatives:

- **Numbered pages.** Rejected. The lists are short in practice, numbered pages add controls and a page state to each screen, and they split a list the server sent whole.
- **Server paging for these lists.** Rejected here. It changes core and ticketing contracts for lists of tens of items, and this change is web-only.
- **Infinite scroll.** Rejected. Keyboard users cannot reach what is after the list, and the end of the page moves.

### TD-012: Ticket cards stack, the search button sits on the input's line, and a visitor's Buy leads to sign-in

Implements: FR-TKT-02, FR-TKT-03, FR-INF-03, NFR-USA-01

- **Ticket cards.** `.item-list li` lays a row out with wrapping, so a card's title, details and Buy button shared a line only when they fitted. Ticket cards are now a two-column grid: the title and details on the left, the one button (Buy, Board) on the right, centred on the card's height. A panel that replaces the button, such as the price confirmation or the boarding form, spans the card below. The owner first saw a stacked card and preferred the button on the right.
- **Search and filter rows.** `.btn-primary` sets `align-self: flex-start`, which put the stop search button on the label's line. In `.search-form` and `.filter-row` the button aligns to the end, and the input and button are both 44 px tall.
- **Visitor's Buy.** A visitor sees a Buy on each ticket type: a link to `/account` with the button style. Its accessible name is "Buy {type} (sign in first)", which starts with the visible "Buy" (WCAG 2.5.3) and says where it leads. The sentence above the list still says a passenger account is needed; its own sign-in link goes, as the Buy now leads there. Staff, who cannot buy, see no Buy.
- **Visitor's My tickets.** The sentence reads "Sign in with a passenger account to see your tickets.", and its "Sign in", in bold, is the link to `/account`, as the owner asked; the "Go to sign-in" link after it goes. The translation holds a `{signIn}` placeholder, so the link stays at the start of the sentence in Portuguese ("Inicie sessão com uma conta…").

Alternatives:

- **"Sign in to buy" as the label.** The owner's first wording, then changed to "Buy" to keep the cards alike for everyone.
- **Keep the purchase flow and ask for sign-in at confirmation.** Rejected. The purchase needs the account for its idempotency key and its intent, so the flow would have to survive a sign-in round trip.

### TD-013: The owner's parody logo in the top bar, with its notice in the page footer

Implements: NFR-USA-03, NFR-USA-01

The owner made the logo with an AI image tool and redrew it as a vector in Inkscape: a yellow pill with an "m" and "is just a bus", a parody adaptation of the Metro Mondego visual identity. It comes in two SVGs in `web/public/brand/`, about 10 KB each, with dark lettering for the light theme and light lettering for the dark theme. The lettering is converted to outlines (Inkscape's text to path, with the Arial Rounded MT Bold it was drawn in), because an SVG shown by `<img>` cannot load fonts and would fall back to another one on most computers. The files hold no script, external reference or embedded image.

- The brand link shows one `<img>`, chosen from the theme in use (`useTheme().theme`), with `alt` "MetroIsJustABus", 64 px high on phones and 72 px on wide screens, with its size set so nothing moves as it loads.
- **Phones:** the top bar is three columns, the logo centred between the bell or Sign in on the left and the menu on the right. The DOM order stays logo, then the bell or Sign in, then the menu, so Tab reaches the logo first although it is drawn second.
- **Scrolling:** after 32 px of scrolling down the bar is compact, the logo 44 px high on phones and 48 px on wide screens; 32 px of scrolling up, or reaching the top, restores it. Counting travel in one direction keeps the bar from flipping when its own change of height moves the page at the end of a short page. The height change is animated over 0.2 s, and not at all with `prefers-reduced-motion`.
- One SVG per theme is sharp at every size and pixel density, so the page loads one small file and needs no `srcset`.
- The owner's notice, translated, is the only content of the page footer, on every screen, in small muted text at the bottom of the page: the logo and graphics are AI-generated, the design is a parody adaptation, the app is not affiliated with, endorsed by or connected to Metro Mondego or any transit authority, and it is an academic project for the Automated Software Development (ADS) course at the University of Coimbra, not a real transport service. The logo is on every screen, so the notice is too. The first version put it after the last block of the home page, where the owner found it read as part of the content.
- The palette stays as in TD-005. Metro Mondego's own name, logo and imagery are not used.
- **The tab icon** is the same logo, in the version of the theme in use, as the top bar's: one `link#app-icon` in `<head>`, above `theme-init.js`, which points it at `logo-dark.svg` or `logo-light.svg` before the first paint, and `ThemeProvider` repoints it when the choice or the system setting changes. The browser letterboxes the 800 × 440 pill into its square, so no separate square file is kept. The first version used two links with `media="(prefers-color-scheme: dark)"`; they followed the system only, not a theme chosen in the menu.

The owner and the reviewer decide whether a parody of a real operator's identity is acceptable for the project; the disclaimer is the owner's text.

Alternatives:

- **The 800 px PNG, shrunk by the browser.** The first version. Rejected: the small lettering blurred on 1x screens, and every visitor downloaded about 33 KB for an image shown at 100 px.
- **PNGs resized ahead of time, offered through `srcset`.** The second version: sharper, but still soft on 1x screens at 64 px, and 18 files to keep in step with the design. Replaced when the owner supplied the vector.
- **The SVGs with live text.** Rejected. Visitors without Arial Rounded MT Bold would see the lettering in another font.
- **The disclaimer in the gear menu or on System status.** Rejected. Both are opened on purpose, so most visitors would never see it.
- **A logo that shrinks continuously with the scroll position.** Rejected. It redraws on every scroll event, and a bar that shrinks by direction is the pattern of mobile browsers' own address bars.

### TD-014: Every list has a search form that stays under the top bar

Implements: FR-INF-01, FR-INF-03, FR-INF-08, FR-TKT-02, FR-TKT-06, FR-SUB-02, NFR-USA-01, NFR-USA-03, NFR-USA-04

The owner asked for a search on every screen with items, which stays in view as the page scrolls.

- `useListSearch` (`web/src/shell/ListSearch.tsx`) gives a list its form, the matching items and a "Nothing matches your search." status. It searches in the browser, as these endpoints answer the whole list and the lines one has no name filter. The search runs on submit, as the stop search always has, so the list does not jump under a screen reader at each key. It ignores case and accents, by Unicode decomposition, and word order: each word must be in the item's text.
- What each list is found by: lines, by code and name; disruptions, by type and description, on top of the line and stop filters; ticket types, by name and conditions; the passenger's tickets, by type name and state; subscriptions, by the followed line's code and name or the stop's name, the kind and the state; staff stops by name, lines by code and name, ticket types by name (an unpublished type by its id), schedules by name and line, and trips by departure time, once a line is chosen.
- The stop list keeps core's search by name (FR-INF-03), in the same form.
- A search is a new `resetKey` for `useShowMore`, so its results start from the first 15.
- `.search-form--sticky` is `position: sticky` at `top: var(--top-bar-h)`, on the card's colour with a rule under it, so items scroll under it. The top bar changes height as the logo shrinks (TD-013), so the shell keeps `--top-bar-h` on the root element equal to the bar's height with a `ResizeObserver`. The form sticks inside its card, and leaves with it.
- Lists the server pages with a cursor (notifications, audit trail, staff tickets, staff disruptions, activity) get no search: a search in the browser would only search the pages loaded so far.

Alternatives:

- **Search as you type.** Rejected. The list changes under a screen reader at each key, and the stop search, which asks core, would send a request per key.
- **A search parameter on each endpoint.** Rejected here. It changes core, ticketing and notification contracts for lists of tens of items, and this change is web-only.
- **A sticky top bar that grows to hold the search.** Rejected. Each screen's search belongs to its list, and the bar holds the same items on every screen.

### TD-015: Buttons sit to the right of what they act on, and centred where they add to a list

Implements: NFR-USA-01

At the owner's request:

- **Account.** Save profile is to the right of the display name field, on its baseline (`.inline-form`). Delete my account is to the right of its explanation (`.split-row`). Sign out is at the right of the card. On a narrow screen each button keeps to the right while its field or text is wide enough, then wraps under it.
- **Subscriptions.** The "See your notifications" link goes: the bell in the top bar leads there. Save preferences and Save windows are at the right, and Add a window is centred under the windows, apart from Save windows.
- **Notifications.** Refresh is at the right of the description (`.split-row`), not under it.
- **Home.** The quick actions' icon and text are centred in their button.
- **System status.** Check again is centred under the services.

The rows are `.btn-row` with `--end` or `--center` modifiers; the DOM order, and so the Tab order, is unchanged.

### TD-016: Periods are picked by day, with optional times, and either end may stay open

Implements: FR-INF-08, NFR-DAT-03, NFR-USA-01, FR-VAL-09, FR-TKT-10, FR-HIS-02, FR-HIS-03

The owner asked to search the disruptions by time, with From and To fields and a calendar, a day alone being enough: "from that day forward".

- One form holds the words (TD-014), then each end of the period as a day field (`type="date"`) and an optional time field (`type="time"`), with a hint that they are Lisbon time, and one Search button. Search or Enter in any field applies them together; the line and stop filters, which ask core, still apply on change. The browser draws the calendar; nothing is added to the bundle.
- A disruption is kept when it **starts** in the period: from From onwards, and no later than To. A day alone is enough: From means its 00:00, To its last moment, so "To 10 December" includes all of the 10th. A time field is disabled until its day is chosen. `periodInstants` turns the fields into instants with `lisbonLocalToUtc`, as the staff disruption form does, so a period across a clock change is right; `startsWithin` is the rule.
- A To before From is said as a status, and the time fields then filter nothing rather than empty the list.
- An incomplete day, such as "11/12/yyyy", is refused by the browser's own check when searching, which says the field is incomplete.
- The day field is wider than its time, so on a phone it takes the row: at 154 px a tap in its middle landed on the month, and the typed day went astray.
- The form stays under the top bar on wide screens only. On a phone its five fields would cover half the window.
- The filter runs on the current list core already sent: the disruptions endpoint takes a line and a stop but no period.

**On the staff screens.** At the owner's second review, the same fields serve every staff period: the validations, the ticket search (by purchase time), the audit trail and Past activity. `PeriodFields` and `periodBounds` (`web/src/shell/Period.tsx`) are shared.

- `periodBounds` gives the instants the backends take: From's day at 00:00 or at its time, inclusive; To's time plus one minute, or the next Lisbon midnight when To has no time, exclusive. Either end may be empty, and then nothing is sent for it: the ticketing and core endpoints take `from` and `until` each on its own. A To before From says so; a time the clock change skips says that.
- **One end is filled in at first**: From today on Validations, From a week ago on the audit trail, To today on Past activity (so the 31 days ending today), nothing on the ticket search. The first read on Validations and the audit trail sends that `from` and no `until`. The owner found both ends preset to today and changed them each time; and the earlier rule, which wanted both days, refused From alone, which should mean "from that day on".
- Past activity counts whole days and keeps its 31-day limit, so it has no time fields: From alone runs to today, To alone covers the 31 days ending on it (`activityDays`).

Alternatives:

- **Keep the disruptions in effect at some moment of the period.** The first version. Rejected by the owner: from 11 December, disruptions that began on the 10th still showed, and "from that day forward" means those starting then.
- **`datetime-local` fields applied on change.** The first version. A `datetime-local` field reports no value until its time is filled, so a day alone filtered nothing.
- **A period parameter on core's endpoint.** Rejected here: it changes the core contract for a list of tens of items, and this change is web-only.

### TD-017: The staff area is a section of the primary navigation, with a grid of its screens and tables of rows

Implements: NFR-USA-01, NFR-USA-03, FR-ACC-04

At the owner's review of the staff area:

- **Operations in the primary navigation.** Staff get a fourth item, Operations, after Tickets: in the top bar on wide screens and in the bottom bar on phones, whose items share its width. It is current on every `/staff` address and on `/status`. The account menu no longer links the staff area. Visitors and passengers never see the item, and `/staff` still answers them with the access notice.
- **The sections as a grid.** The twelve screens are a grid of joined tiles (`nav.staff-nav`, "Staff sections"), three columns on phones, four from 36rem and six from 60rem, so twelve fill whole rows. The current screen's tile is brand yellow with the underline of the other tabs (TD-010). `/staff` shows the grid, the title and its description; the repeated buttons with descriptions are gone. The twelve are the staff screens, Staff accounts (#181) included; System status, in the top bar menu for everyone (TD-008), is not a tile, so a thirteenth would not leave a row short, but it keeps the grid for staff, with Operations current.
- **The grid stays in reach.** It sticks under the top bar, and a list's search form sticks under it; `useHeightVariable` publishes its height as `--staff-nav-h`, as the top bar's (TD-014). On a phone its four rows would cover a third of the window, so, at the owner's request, it slides up behind the top bar while the user scrolls down and comes back when they scroll up, with the search form following; the top bar's own scroll rule decides (`useCompactOnScroll`, TD-013). Keyboard focus on a hidden tile (`:focus-visible`) brings the grid back; a tapped tile keeps focus without pinning it. Without motion if the system asks for less. The grid is the width of the page's content, so it is centred with it.
- **Titles above the blocks.** The screen's title is an `h2` above its cards (`StaffTitle`), and the first card is named after what it does: "New stop", "New line", "New draft schedule", "Register a disruption", "New ticket type", "Search tickets", "New staff account".
- **Forms centred, the submit on the right.** A form takes the card's centre up to its width; its buttons are a `.btn-row--end`, Cancel before the main action. A hint sits under the field it explains.
- **Tables of rows of one height.** Stops, lines, schedules, trips, disruptions (also in Past activity), ticket types, validations, tickets and staff accounts are tables (`.staff-table`), each row 60 px when its text fits, and the buttons in a last column on the right. Names, codes, stops and emails are shown whole (`.staff-table__text`), wrapping between words, and a row grows when one needs it; a name column keeps 9rem so it does not take one word a line. The first version clamped them to two lines with the whole value as a title, and the owner found stop names cut off. Only free text that can run to paragraphs, a disruption's description, and a note under a name stay clamped. IDs wrap inside a column of 8.5 to 10rem.
- **Tickets, audit trail, Past activity and Occupancy.** The ticket search and the lookup answer in the same table: type with its purchase time as a note, state, journeys left, validity, and the ticket and owner IDs. The purchase time under the type is shown whole, on one line, the column widening for it; a short type name had left it cut. An audit entry lists its fields and then the saved result under the IDs, whatever the width. Occupancy's time column is "Date".
- **Boxes.** A box's first heading or text starts at its padding (`.card > :first-child` has no top margin): a heading's own top margin had doubled the space above it, so most staff boxes began 36 px down and the rest 17 px. A box's description is its first line, above its fields (Occupancy). Totals under a filter form keep 1.25rem from its buttons. The ticket lookup is "Look a ticket up".
- **Counts as a grid.** Every "name: count" figure is a row of equal cells, each name above its value (`StatGrid`): Past activity's trips (total, scheduled, cancelled, withdrawn) and validations (total, accepted, rejected), the Validations screen's totals, announced as they change, and a trip's current occupancy, capacity and available places.
- **The disruption form's trips.** The trips of a line on a day are searched by departure time and shown 15 at a time with Show more, as the other lists (TD-011, TD-014). The search sits inside the disruption's form, which cannot hold a form, so it is a search group whose Enter and button search without registering the disruption. Edit and the confirmations open in a row under the item (`RowPanel`), one at a time (`useRowPanel`); its button says Edit or Deactivate, is named after its item, and has `aria-expanded`, with `aria-controls` while open. Show more skips these rows when moving focus (TD-011). A trip's capacity field and its Save are in two cells joined by the `form` attribute.
- **Tables on phones.** Below 48rem a row of five to seven columns does not fit: names broke mid-word and the buttons slid out of view. Every row is then a block of one shape: the item's name on the left of the first line and its state (`.staff-table__status`) at the right edge, so the states of a list form one column; then its values; then its buttons, on a last line at the right. A value that means nothing alone (a count, an ID, a capacity) shows its column name from `data-label`. The state stays level with the name's first line when the name wraps.
- **The disruption form's lines.** A line's choice takes the list's width, with its text indented under its own start, rather than wrapping at 14rem.

`.table-scroll` is positioned, so the visually hidden heading of the buttons' column stays inside it: without it the heading widened the page on phones. Only the validations table, which can scroll sideways, is a named focusable region; the others would repeat their card's name.

Alternatives:

- **Keep the staff link in the account menu.** Rejected by the owner: it is the staff's main work, and the other areas are in the primary navigation.
- **System status as a thirteenth tile.** The first version, before Staff accounts arrived from main. With thirteen, no column count fills whole rows; the owner chose to drop the tile.
- **A grid always in view on phones.** Rejected: four rows of tiles over a third of a phone's window.
- **A grid that scrolls away on phones.** The first version. The owner asked for it to come back on scrolling up, as the top bar does.
- **Phone tables scrolling sideways.** The first version: the buttons were out of view and the first column a word wide.
- **The state right after the name on phones.** The first version of the ordering: the owner found the tags at a different place on each row, aligned with nothing.
- **Names clamped, with the whole value as a title.** The first version. A title is not shown on touch screens or to the keyboard, and the owner could not read the stops.

### TD-018: Password fields can be shown, and sign-up asks for the password twice

Implements: FR-ACC-01, NFR-USA-01, NFR-USA-03

At the owner's request:

- **A show button inside the box.** The password fields of sign-in, sign-up, the password change (current and new) and a new staff account are `PasswordInput` (`web/src/shell/PasswordInput.tsx`): the input and, on its right inside the border, a button with an eye. Its name stays "Show password" and `aria-pressed` says whether it is shown, so a screen reader hears one control that toggles. The input keeps room on its right for the button, and its type turns to `text` while shown. The button is not a submit.
- **Typed twice at sign-up.** "Repeat the password" follows the password. If they differ, nothing is sent and the form says so; both fields keep what was typed, so the person can see which to fix.
- **No show button on a repeat or a confirmation.** The repeat exists to catch a typo made without looking; showing it would invite copying the first field by eye.

Alternatives:

- **A show checkbox under the form.** Rejected: the owner asked for the button inside the box, the pattern of most sign-in screens.
- **The repeat with its own button.** Rejected as above.

### TD-021: Answers where the action happened, and what a full walkthrough found

Implements: FR-NET-01, FR-NET-02, FR-TKT-09, FR-OCC-03, FR-DIS-01, FR-SUB-02, FR-VAL-01, FR-ACC-02, FR-ACC-03, FR-NET-04, NFR-USA-01

Claude Code went through every operation in a visible browser for the owner, then fixed what the walkthrough found and what the owner added:

- **A row's answer under its row.** Edit, Deactivate, Reactivate and Save capacity on a list row showed their answer in the create box above the list. Staff scrolled down to the row saw nothing happen, even for "This stop is still in use". `useStaffWrite` now takes `at`, the row's id: its answer shows in a full-width row right under that row (`RowFeedback`), and the create box shows only answers about no row. This applies to stops, lines, ticket types and trips. A subscription's failed Pause or Remove already belonged to its item and now shows in the same kind of row.
- **Subscriptions as a table.** The followed lines, stops and trips are a table like the other lists: Following, Type, Notifications (a state tag) and the buttons. On phones each row has the staff lists' shape (TD-017).
- **Message boxes spaced on both sides.** The green, red and yellow boxes had a bottom margin only, so a box shown after a form or a link touched it: 0 px under the ticket type and disruption forms, 2 px under a schedule's back link. Paragraphs inside some boxes kept their margins, leaving 25 px above the text and 9 px below. Every box now has 0.75rem above it as well, except inside a stack whose gap already spaces it, and its first and last children have no outer margin.
- **Every missing field at once.** The disruption form stopped at the first broken rule, so an empty form took several sends to complete. `disruptionBody` returns every broken rule in the form's order, and the form lists them under "Fix these before sending:".
- **A wrong current password keeps the new one.** add-web-password-change TD-002 cleared all three fields after any answer. A wrong current password now clears only that field: nothing was changed, and the new password need not be typed twice again. Any other answer still clears all three, as the change may have been made. The `accounts` spec's password change requirement said every answer clears the three fields, so this change modifies it.
- **Boarding waits for a trip.** With no trip of the line running, the board form said so and left the passenger to choose the line again. It now reads the line's trips again every 30 s while the tab is shown, and has a Check again button.
- **Signing out leaves screens that need an account.** Signing out on a staff screen, Subscriptions or Notifications left a refusal on screen. It now goes to the home page; other screens stay where they are.
- **Publishing says which departures get no trip.** Core generates no trip whose first stop is already past (TD-004 of the schedule planner). The publish question now says so, because a schedule published at noon for a day starting at 06:00 has no morning trips.
- **The account screen is "Account".** At the owner's request the sign-in screen is titled "Account" ("Conta"), with "Sign in or create an account." under it. Staff sign in there too.

The walkthrough also found that a Windows checkout (`core.autocrlf`) gives `infra/rabbitmq/load-definitions.sh` CRLF endings. The broker loader then fails on `set -eu\r`, the broker users are never created, and `core-worker` and `notification-worker` never start, so no event reaches notification. A root `.gitattributes` keeps `*.sh` LF on every system. This is outside the web application but blocked the walkthrough.

### TD-020: The account screen in one centred column

Implements: FR-ACC-03, NFR-USA-01

At the owner's review of the account screen, as the staff forms (TD-017): the profile details, the name form and the password form share one centred column of up to 28rem, under left-aligned headings, and each form's button is under its fields on the right. The name has its own heading, "Change name", and its button says what it saves, "Save new name". The first version put Save profile beside the name field (TD-015), which the owner found out of line with the password form under it.

### TD-019: Portuguese of Portugal, in the words a transport app uses

Implements: NFR-USA-04

The owner found "título" for ticket. In pt-PT a ticket is a "bilhete"; "título de transporte" is the legal term, not what a passenger reads. A pass over `pt.ts` changed, besides it: staff to "o staff", the owner's choice over "a equipa" and "o pessoal", search to "Procurar", "você" to "si", capacity to "Capacidade", display name to "Nome de apresentação", and titles to sentence case ("Linhas e paragens", "O seu perfil", "ID de correlação"). The compact disruption note on lines and stops names the effect as a state in both languages, Delayed, Cancelled or Diverted (Atrasada, Cancelada, Desviada), rather than the noun of the disruption's type; the full card keeps the noun. A ticket type's price hint is an example in each language's own decimal separator, "For example: 1.60" and "Por exemplo: 1,60": the field takes either separator (`eurosToCents`).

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
- **Show more hides items from the browser's find in page** (TD-011). Every such list has its own search (TD-014), which finds items past the first step.
- **The sticky search form covers part of the window** (TD-014): about 90 px on a phone, under the top bar and above the bottom bar. It sticks only within its card, and the list scrolls under it.

## Rollback

Web-only change with no data. Rolling back is redeploying the previous web image. The `mijab.theme` key left in browsers is ignored by the old version.
