# Design

## Context

`web` has the application shell, `BackendClient` (consultation profile: 200 ms per attempt, one retry after 50 ms for a `GET`; other methods never retry), `AuthProvider` with the Core access token and `expireSession`, the network consultation screens and the ticket screens (#115). `/subscriptions` is a placeholder. Notification serves subscriptions and preferences (#81) and the notification history (#84) under `contracts/openapi/notification-v1.yaml`, verifies the token itself and answers `503 DEPENDENCY_UNAVAILABLE` when its database is down or slower than its 150 ms statement timeout. A notification carries no text: web builds the sentence from `event_type` and `change_type` and shows the snapshot (notification TD-003). Matching and delivery (#43, #44) are not built yet, so deployed histories are empty until they land. See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Passenger screens for FR-SUB-01 to FR-SUB-03 and FR-NOT-06 against `notification-v1.yaml`.
- Following a line, stop or trip from the screen where the passenger sees it.
- A notification history whose sentences come from translation files and the event data (FR-NOT-02).
- Every other screen keeps working when Notification is down (NFR-AVL-01, Invariant 7).

**Non-Goals:**
- Polling for new notifications or an unread badge: ADR-007 allows polling, but the history screen with a manual refresh covers FR-NOT-06, and a badge needs a "read" state the contract does not have.
- Time windows for notifications (FR-SUB-04, #46): not in the contract yet.
- Staff screens and end-to-end tests on the deployed system (#61, #62).

## Decisions

### TD-001 — One typed client, reads retried, writes retried only by the passenger

Serves: FR-SUB-01, FR-SUB-02, FR-SUB-03, FR-NOT-06, NFR-COM-05, NFR-COM-06

`NotificationClient` (`web/src/api/notification.ts`) wraps the Notification `BackendClient` with one method per passenger operation and the schema types. Every call sends the passenger's token.

- **Communication**: synchronous REST through the nginx `/api/notification/` proxy. The passenger waits on screen for the answer (NFR-COM-04). Contract: `contracts/openapi/notification-v1.yaml`.
- **Reads** (subscriptions, preferences, notification pages): the consultation profile, 200 ms per attempt and one retry after 50 ms, 450 ms worst case.
- **Writes** (subscribe, pause or resume, remove, replace preferences): 1 s per attempt and no automatic retry. Notification answers within its 150 ms statement timeout, but a connection can take longer to open, and a write that times out on the client may still have committed. `BackendClient` gains `put` for the preferences.
- **Duplicates**: every write is safe to repeat, so the passenger may retry. `PUT` and `PATCH {active}` set a state. A repeated `POST` answers `409 SUBSCRIPTION_ALREADY_EXISTS`, which the screen treats as "already following" and reloads the list. A repeated `DELETE` answers `404 SUBSCRIPTION_NOT_FOUND`, which the screen treats as removed and reloads the list.
- **Dependency down**: the notification parts show a translated message with the `correlation_id` and a retry action. Nothing else on the screen depends on them.
- **Consistency**: each operation is one call to one component, so there is no multi-component operation (NFR-COM-07 does not apply).

Alternatives considered:
- **Automatic retry of writes**: rejected. `BackendClient` retries only `GET`, which keeps the rule simple: the passenger decides, and every write is idempotent or answers a duplicate with a known code.
- **Consultation timeout for writes**: rejected. 200 ms leaves no room for a new database connection, so a healthy write could time out and be shown as failed although it committed.

### TD-002 — One subscriptions state shared by the follow control and the list

Serves: FR-SUB-01, FR-SUB-02, NFR-AVL-01, NFR-SEC-01

A `SubscriptionsProvider` loads the signed-in passenger's subscriptions once (`GET /api/v1/subscriptions`) and exposes them with `follow`, `setActive` and `remove`. Visitors and staff load nothing. The `FollowControl` on the line, stop and trip screens and the `/subscriptions` screen use the same state, so a change on one shows on the other without another read.

| Outcome | Screen |
|---|---|
| `201`, `200`, `204` | the subscription is added, updated or removed in place |
| `409 SUBSCRIPTION_ALREADY_EXISTS` | "already following", the list reloads |
| `404 SUBSCRIPTION_NOT_FOUND` | the list reloads (it was removed elsewhere) |
| `422 SUBSCRIPTION_LIMIT_REACHED` | "You can follow at most 100 lines, stops and trips" |
| `401` to the passenger's action (subscribe, pause, resume, remove, save preferences) | the session expires; the screen shows the "session expired" notice with a sign-in link |
| `401` to a read (the subscriptions list, the preferences, a history page) | a "could not confirm your sign-in" message with Retry; the session is kept |
| timeout, network failure, `502`, `503`, `504`, other | a translated message with the `correlation_id` and Retry, which repeats the read or the action |

Why a `401` is treated differently: the subscriptions list is read in the background on every screen as soon as a passenger signs in. Notification checks the same core-signed token as core and ticketing, so a `401` from it on a read means Notification has a stale public key or a skewed clock, not that the session ended. Ending the session then would sign the passenger out of tickets and accounts because of a Notification fault (NFR-AVL-01). A `401` to an action the passenger chose ends the session, as the other screens do: by then the passenger expects to be asked to sign in. A token that has really expired is still caught: `AuthProvider` drops it on reload, and core, ticketing and the next action end the session.

A `401` from Notification ends the session while `AuthProvider` may still be reading `/accounts/me` with the same token. `AuthProvider` counts sessions, and a late account answer for an ended session is ignored, so it cannot hide the "session expired" notice.

The `/subscriptions` screen names each subscription from core: lines and stops from the public lists, a trip from its own read, with the line code, the first stop time and the service day. If core does not answer, the subscription is still listed with its type and can be paused or removed. A target that core no longer lists (a deactivated line or stop, a deleted trip), a withdrawn trip, or a trip whose last stop's expected time has passed reads "no longer in service". Core keeps past trips (Invariant 9), so a trip that has run still answers `200`, and the screen decides from its status and times. A cancelled trip keeps its name and shows "Cancelled". Each item carries the same disruption highlight as the line, stop and trip screens, from core's disruption list.

The screens say "Follow", "Pause", "Resume" and "Stop following". These are the user-interface labels for creating, pausing, resuming and removing a subscription. The specs, code types and API calls keep the domain term "subscription".

Alternatives considered:
- **Each control reads its own subscription**: rejected. The contract has no read by target, so each would list all subscriptions anyway.
- **Follow only from the subscriptions screen, by id**: rejected. Passengers do not know core ids; they follow what they are looking at.

### TD-003 — Notification text from translation files and the snapshot

Serves: FR-NOT-02, FR-NOT-06, NFR-USA-04, NFR-DAT-03

Each of the 16 `change_type` values has a translation key with the sentence, for example "A trip you follow is delayed". Details come from the snapshot according to its schema:

| `change_type` | Details shown |
|---|---|
| `core.trip.*` | the line code, the first stop's time and the service day, with a link to the trip |
| `core.disruption.*` | the disruption type, its description and its window in Lisbon time |
| `core.schedule.*` | the schedule name, its line and its validity dates |
| `core.line.*` | the line code and name |
| `core.stop.*` | the stop name |

Each notification also shows when the change happened and its delivery status: notification stores a notification only when it delivers it (ADR-007), so `delivered_at` is the delivery time. Times are shown in `Europe/Lisbon`; a trip's time is its schedule time, which may pass 24:00. Line codes for trip and schedule notifications come from core's public line list; without it the sentence is shown without the code. A `change_type` this version of web does not know shows the event type tag and one generic sentence, "Something you follow changed", without details, so a newer core event is never hidden. A known `change_type` whose snapshot lacks a field, or has a time that is not a valid date, keeps its own sentence and leaves out only the details it cannot read, so a malformed snapshot never breaks the screen.

Alternatives considered:
- **Text built by notification**: rejected by notification TD-003. Translation belongs to the client.
- **Read the current line, stop or trip from core for each notification**: rejected. History shows the change as it happened, and the snapshot already holds it.

### TD-004 — History by page, refreshed by the passenger

Serves: FR-NOT-06, NFR-COM-05

`/notifications` reads the first page of 20 and shows "Show older notifications" while `next_cursor` is not null; each click appends the next page. "Refresh" reads the first page again. The screen does not poll (Invariant 8). An error on a later page keeps the notifications already shown and offers a retry of that page.

Alternatives considered:
- **Read every page at once**: rejected. History is kept without a time limit, so it can grow without bound.

### TD-005 — Preferences as a set of event types

Serves: FR-SUB-03

The `/subscriptions` screen shows the four event types (delay, cancellation, diversion, schedule change) as labelled checkboxes filled from `GET /api/v1/notification-preferences`, and "Save" replaces the set with `PUT`. An empty set is allowed, with a note that no notifications will be received. While a save is in progress the checkboxes are disabled, so the answer cannot overwrite a newer choice.

## Risks / Trade-offs

- [Histories are empty until matching and delivery exist (#43, #44)] → The history screen is tested against contract-shaped doubles, and an empty history says so. Verification on the deployed system is deferred to #62.
- [Core v2 line and stop events (#106)] → Notification may store `core.line.*` and `core.stop.*` notifications with `event_version` 2. Their snapshots have the same fields as v1, and the details are read by field, so both show the same.
- [A trip subscription costs one core read per trip on the subscriptions screen] → A passenger has at most 100 subscriptions, and each trip label loads on its own, so a slow or failing read only affects its own line.

## Migration Plan

No data or deployment change. Rollback is redeploying the previous `web` image.
