# Design

## Context

See proposal.md (Why). The current state that shapes the approach:

- Notification is a Flask app with `/health` and `/version` from `platform_common.runtime`, migrations
  `001_foundation` (`processed_events`) and `002_application_privileges`, applied by the `notification-migrate`
  step (ADR-004). Default privileges give `notification_app` data rights on every table that later migrations
  create.
- Under ADR-005 core signs RS256 access tokens with claims `sub`, `role`, `iss`, `aud`, `iat`, `exp` and no
  personal data (`contracts/tokens/access-token-v1.schema.json`). Core issues them at login since #83, and
  verifies them with `platform_common/auth.py`, which this change uses too (TD-008). Compose already passes
  `JWT_PUBLIC_KEY` to notification.
- Notification never calls core (ADR-001). It has no copy of lines, stops or trips. How it gets the relations
  it needs for indirect matching is an open decision that belongs to #43.
- The team decided on in-app delivery only (issue #73). The change `adopt-in-app-notifications` records it as
  ADR-007 and rewords FR-SUB-03 to "the types of events of interest", without channels. It merged in #80.
- `core/trips` is the reference for the layering: handler (`api.py`) → service (no HTTP, no SQL) →
  repository (SQL only), with database failures mapped to `503 DEPENDENCY_UNAVAILABLE`.
- CI's backend job installs the requirements of core and ticketing (#85). This change adds notification's
  (task 1.1).

## Goals / Non-Goals

**Goals:**

- The data model and API that #43 (matching) and #60 (web screens) build on, without waiting for either.
- Token verification that ticketing can reuse unchanged.

**Non-Goals:**

- Matching events to subscriptions, including the mapping of core event types to event types of interest
  (#43). TD-003 records the intended mapping so that the categories make sense, but #43 implements it.
- Removing subscriptions and preferences on `core.account.deleted` (ADR-007). It needs the event consumer (#42).
- Time windows (FR-SUB-04, #46). They will be an optional field of the preferences.
- Checking that a target exists in core (TD-005).
- Moving core's own `core/database.py` to the shared `connect` (TD-009). That is a refactor for the core owner.

## Decisions

### TD-001: Subscription and preference tables come with this feature

Serves: FR-SUB-01, FR-SUB-02, FR-SUB-03, NFR-DEP-08, NFR-DAT-01.

Migration `003_subscriptions` creates `subscriptions` and `notification_preferences`. Issue #40 lists all
notification tables, but the `notifications` table depends on delivery decisions that #43 and #44 have not made
yet. Each feature adds the tables it uses. #40 keeps the `notifications` table and the retention summary.

- **All notification tables now (#40 first).** Rejected: the `notifications` columns (deduplication key,
  delivery status, attempts) would be guessed before their design, and a wrong guess cannot be edited once the
  migration is on `main`.

### TD-002: Preferences hold only event types of interest

Serves: FR-SUB-03, FR-NOT-02.

Preferences are `{"event_types": [...]}`. There is no channel field, because delivery is in-app only (issue
#73, ADR-007). This change depends on `adopt-in-app-notifications` merging first.

- **A channel list with the single value `in_app`.** Rejected for the reason ADR-007 gives: unsubscribing or
  selecting no event type already stops notifications, so the field would have no behaviour behind it. If the
  team ever adds a channel, an optional `channels` field can be added to the same version.

### TD-003: Four event types of interest, all enabled by default

Serves: FR-SUB-03, FR-NOT-01.

The event types of interest are `delay`, `cancellation`, `diversion` and `schedule_change`. The first three are
the disruption types of the domain language. `schedule_change` covers the other changes to published
information (FR-NET-06). A passenger who never stored preferences gets all four, so subscribing is enough to
get notified. An empty list is valid and means no notifications.

The intended mapping of core event types, which #43 implements:

| Event type of interest | Core events |
|---|---|
| `delay` | `core.trip.delayed`; `core.disruption.*` with type `delay` |
| `cancellation` | `core.trip.cancelled`, `core.trip.reinstated`; `core.disruption.*` with type `cancellation` |
| `diversion` | `core.trip.diverted`; `core.disruption.*` with type `diversion` |
| `schedule_change` | `core.trip.updated`, `core.trip.withdrawn`, `core.schedule.published`, `core.schedule.withdrawn`, `core.line.updated`, `core.line.deactivated`, `core.stop.updated`, `core.stop.deactivated` |

`core.line.created` and `core.stop.created` concern nothing anyone can be subscribed to yet.
`core.trip.scheduled` does not reach notification (`contracts/README.md`): a schedule publish produces one per
generated trip, and `core.schedule.published` already covers that change.
`core.account.deleted` is cleanup, not a notification.

- **Core event type names as preferences.** Rejected: web would depend on the internal event catalogue (20
  names), and every new event type would change the preferences API.
- **Event types per subscription.** Rejected: FR-SUB-03 asks for preferences of the passenger, and a second
  filter on every subscription doubles the rules for the same need (KISS).
- **No preferences stored means no notifications.** Rejected: a passenger who subscribes would get nothing until
  they also visit the preferences screen.

### TD-004: Modifying a subscription means pausing or resuming it

Serves: FR-SUB-02.

A subscription has an `active` flag. `PATCH` takes exactly `{"active": true|false}`. #43 matches active
subscriptions only. The target is the identity of a subscription and cannot be changed.

- **Changing the target with `PATCH`.** Rejected: it is the same as remove and subscribe, and it would make a
  subscription id point at something else over time.
- **No modification.** Rejected: FR-SUB-02 asks for it, and pausing a subscription without losing it is the
  useful case (for example, a line the passenger takes only part of the year).

### TD-005: Target ids are not checked against core

Serves: FR-SUB-01, NFR-AVL-01.

Notification validates the target type and the UUID format and stores the id. It does not check that the
line, stop or trip exists. It cannot ask core (ADR-001), and it has no local copy of the network until #43
resolves that open decision. An id that matches nothing in core never matches an event, so it can only cause
an unused subscription. Web offers only ids it read from core.

- **Wait for the local copy from #43.** Rejected: it would block a Must requirement on an open decision. If #43
  adds a local copy, a check (`422 TARGET_NOT_FOUND`) can be added as a coordinated contract change.
- **Call core.** Rejected: the architecture forbids notification → core.

### TD-006: Duplicates are prevented by a database constraint and answered with 409

Serves: FR-SUB-01, NFR-COM-06, NFR-REL-01.

`subscriptions` has `UNIQUE (account_id, target_type, target_id)`. The repository inserts directly, and a
`UniqueViolation` becomes `409 SUBSCRIPTION_ALREADY_EXISTS`. A retried or concurrent subscribe therefore never
creates a second row (invariants 4 and 5). Preferences are replaced with one `INSERT ... ON CONFLICT
(account_id) DO UPDATE`, so a retried `PUT` gives the same result.

- **An `Idempotency-Key` header.** Rejected: the target is already a natural key, so a key table would add
  nothing. The project rule asks for keys on effect-creating calls such as purchases and notifications, which a
  subscription is not.
- **Answering a repeated subscribe with `200` and the existing subscription.** Rejected: the project's status
  codes reserve 409 for duplicates, and web can treat `SUBSCRIPTION_ALREADY_EXISTS` as "already subscribed".
- **Check first, then insert.** Rejected: two concurrent requests both pass the check (unguarded
  read-modify-write).

### TD-007: At most 100 subscriptions per passenger, and the list is not paginated

Serves: FR-SUB-02, NFR-SEC-08.

The subscribe transaction takes `pg_advisory_xact_lock` on the account, counts the account's subscriptions and
inserts only below 100; otherwise `422 SUBSCRIPTION_LIMIT_REACHED`. With the limit, the list endpoint returns
everything at once, newest first (`created_at DESC, id`). The lock serialises only the subscribe requests of one
account, so concurrent requests cannot pass 100.

The wait for the lock counts toward the 150 ms `statement_timeout` (TD-009). If one account's subscribes queue
for longer than that, the waiting request gets `503 DEPENDENCY_UNAVAILABLE` instead of the `409` or `201` the
spec scenarios describe, and the client can retry. Each request holds the lock for one count and one insert,
so this needs many simultaneous subscribes from one passenger.

- **Pagination without a limit.** Rejected: more code in notification and web, and the number of subscriptions
  per passenger is small anyway. Matching cost (#43) would also grow without bound.
- **Limit without the lock.** Rejected: two concurrent subscribes at 99 would both pass.

### TD-008: Token verification with core's `platform_common/auth.py`

Serves: NFR-SEC-01, FR-SUB-01, FR-SUB-02, FR-SUB-03.

Notification verifies access tokens with the shared module that core added in #83. `create_app` loads
`JWT_PUBLIC_KEY` with `load_public_key`, builds a `TokenVerifier` with the injected clock and installs it with
`install_auth`. Every route uses `require_auth("passenger")`, which reads `Authorization: Bearer` and verifies the
token before the handler runs, and so before body validation and database access. The account comes from
`g.principal.account_id`. The verifier allows only `RS256`, requires `sub`, `role`, `iss`, `aud`, `iat` and
`exp`, checks `iss == "core"`, `aud == "metroisjustabus"` and `role` in `passenger`/`staff`, checks expiry
against the injected clock, and accepts `sub` only as a UUID in the canonical form of the token contract.

- Missing or invalid token: `401 AUTHENTICATION_REQUIRED` with `WWW-Authenticate: Bearer`. The token is never
  logged or returned.
- Valid token with role `staff`: `403 FORBIDDEN`.
- A missing, malformed or placeholder `JWT_PUBLIC_KEY`, or an RSA key under 2048 bits, stops notification at
  startup, as it stops core. The error names the variable, never its value. CI's development deployment
  generates a throwaway key pair (ADR-008), and every other environment holds core's real public key (ADR-005).

How this was reached: this change first added its own `auth.py` (`require_role`, the key read on the first
request, `500 CONFIGURATION_ERROR` with the placeholder). #83 added a module at the same path with a different
API, so only one could merge. The core and notification owners agreed in #83 to keep core's module and to move
this change's canonical-`sub` check into it. #83 merged first, and this change adopted the module when it merged
`main` again.

`PyJWT[crypto]` and `cryptography` stay pinned in `notification/requirements.txt`, at the same versions as core.
They implement the token format ADR-005 chose, so they need no ADR of their own.

- **Keep this change's module.** Rejected: core issues the tokens, so core owns the check, and two modules at the
  same path cannot both merge. A key checked at startup also shows a wrong deployment at once, instead of on
  every request.
- **Read the key per request, so the app starts with the placeholder.** Rejected: a ready `/health` would hide a
  deployment that rejects every passenger. Since ADR-008 every environment, CI included, has a real key.
- **A verifier inside notification.** Rejected: ticketing must apply exactly the same rules (ADR-005), and two
  copies could drift (DRY).

### TD-009: Database connection with timeouts in `platform_common/db.py`

Serves: NFR-COM-05.

`connect(url, component)` opens a psycopg connection with a 2 s connect timeout and a 150 ms statement timeout,
the same values as `core/database.py`, which keep a request inside the 200 ms per-attempt consultation budget.
Connection and timeout errors become `DependencyUnavailable`, which notification maps to
`503 DEPENDENCY_UNAVAILABLE`. The URL is never logged, because it holds the password. Each request uses one
connection and one transaction.

- **A copy of `core/database.py` in notification.** Rejected: ticketing would make a third copy. Moving core
  onto the shared function is left to the core owner (Non-Goals).
- **A connection pool.** Rejected for now: the request rate is small, and a pool adds lifecycle code. It can
  replace `connect` later behind the same interface.

### TD-010: Layering and contract

Serves: NFR-COM-03, NFR-TST-04.

`notification/subscriptions/` follows `core/trips`: `api.py` (authentication, validation of every input,
mapping of results and errors), `service.py` (rules: default preferences, limit, not-found), `repository.py`
(SQL). `contracts/openapi/notification-v1.yaml` moves from OpenAPI 3.0.3 to 3.1.0, like `core-v1.yaml`, so it
can `$ref` the shared `uuid`, `utc_instant` and Error schemas. Nobody consumes it yet, so the version bump
breaks nothing. `testsupport/contracts.py` gets the OpenAPI document as a parameter (default core), so the same
helpers validate notification's responses.

- **Separate packages for subscriptions and preferences.** Rejected: both are one capability and share
  authentication and errors. Preferences add two handlers and one repository method.

## Cross-component interactions

- **web → notification (REST, synchronous).** The passenger waits for the result of each action (NFR-COM-01).
  Contract: `contracts/openapi/notification-v1.yaml`. Timeout and retries are web's: the consultation budget,
  200 ms per attempt. Web retries only `GET` once after 50 ms (`web-app-shell` spec). A retried `PUT` or
  `PATCH` gives the same result, a retried `POST` answers `409 SUBSCRIPTION_ALREADY_EXISTS`, and a retried
  `DELETE` answers `404`, so no retry creates a duplicate (TD-006). When notification or its database is down,
  web gets a network error or `503 DEPENDENCY_UNAVAILABLE` and shows only the subscription screens as
  unavailable (NFR-AVL-01, NFR-AVL-03). No operation spans components, so no consistency mechanism is needed
  (NFR-COM-07).
- **core → notification.** No runtime interaction. Tokens are verified with the configured public key
  (ADR-005), so notification serves passengers while core is down.

## Data

Owner: notification. Migration `003_subscriptions` (with `003_subscriptions.rollback.sql`), additive.

- `subscriptions`: `id` UUID primary key (`gen_random_uuid()`), `account_id` UUID, `target_type` text with
  `CHECK (target_type IN ('line', 'stop', 'trip'))`, `target_id` UUID, `active` boolean default true,
  `created_at` and `updated_at` timestamptz in UTC. `UNIQUE (account_id, target_type, target_id)`, which also
  serves the per-account queries. Index on `(target_type, target_id)` for matching in #43. No foreign keys:
  accounts, lines, stops and trips live in core's database.
- `notification_preferences`: `account_id` UUID primary key, `event_types` text array with a `CHECK` that it
  contains only the four types and no duplicates, `updated_at` timestamptz. A missing row means the defaults
  (TD-003).

Compatibility: the previous release only serves `/health` and `/version` and never touches the new tables, so
it keeps working against the migrated database.

Lifecycle and retention (NFR-DAT-01):

- A subscription lives from subscribe until the passenger removes it or the account is deleted. Removal deletes
  the row. Subscriptions are current choices, not history, and FR-HIS-01 does not list them. Pausing keeps the
  row.
- Preferences live until the account is deleted. Replacing them overwrites the row.
- Account deletion removes both (ADR-007), implemented with the event consumer in #42.
- A subscription to a trip that has run stays until removed. Expiring it needs trip times, which notification
  learns only once #43 decides how it gets network data.

## Risks / Trade-offs

- [The team revisits ADR-007] → ADR-007 and the FR-SUB-03 rewording merged in #80. If channels come back later,
  they return as an optional field of the preferences (TD-002), which is backward compatible.
- [Stored target ids may not exist in core] → They never match an event, so the only effect is a useless
  subscription. Web offers only ids it got from core. #43 can add a check (TD-005).
- [Tests do not depend on core's login] → Tests sign their own RS256 tokens with a key pair generated in the
  test. Since #83, core issues tokens, and a compose check used a token from core's login (review.md).
- [The advisory lock makes one account's subscribes wait for each other] → Only one passenger's own requests
  queue, and each holds the lock for one count and one insert. A wait longer than the statement timeout
  answers `503`, not `409` (TD-007).
- [Shared code changes reach every backend image] → The only addition, `connect` in `db.py`, is a new
  function. Nothing that core or ticketing calls changes, and their tests run in the same CI job.

## Migration Plan

1. `adopt-in-app-notifications` merged before this change (#80).
2. Deploy as usual: `notification-migrate` applies `003_subscriptions`, then the new notification image starts.
   The `JWT_PUBLIC_KEY` secret must hold core's real public key in each environment, as ADR-005 already requires.
   Without a valid key, notification does not start (TD-008).
3. Rollback: redeploy the previous notification image. It ignores the new tables, so they and their data stay.
   `003_subscriptions.rollback.sql` drops them and is meant only for disposable databases or an explicitly
   authorised data removal.
