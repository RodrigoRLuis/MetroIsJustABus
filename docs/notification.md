# Notification service

Notification owns passengers' subscriptions, notification preferences, the matching of core changes to
subscribers, delivery and notification history (FR-SUB, FR-NOT). Delivery is in-app only (ADR-007).
Notification never calls core (ADR-001). It learns about changes only from core events, and it verifies access
tokens itself with core's public key (ADR-005).

Status: subscriptions and preferences are implemented (FEAT-NOT-02, change
`add-subscriptions-and-preferences`). Event consumption (#42), matching (#43), delivery (#44), history (#45)
and time windows (#46) follow.

## Passenger API

The contract is [`contracts/openapi/notification-v1.yaml`](../contracts/openapi/notification-v1.yaml). Every
operation below needs an access token with role `passenger` (`Authorization: Bearer <token>`). The account is
always the token's `sub`; a request never names an account.

| Operation | Success | Error codes |
|---|---|---|
| `GET /api/v1/subscriptions` | `200` with all of the passenger's subscriptions, newest first | `AUTHENTICATION_REQUIRED` 401, `FORBIDDEN` 403, `DEPENDENCY_UNAVAILABLE` 503 |
| `POST /api/v1/subscriptions` `{target_type, target_id}` | `201` with the new, active subscription | `VALIDATION_ERROR` 400, 401, 403, `SUBSCRIPTION_ALREADY_EXISTS` 409, `SUBSCRIPTION_LIMIT_REACHED` 422, 503 |
| `PATCH /api/v1/subscriptions/{subscription_id}` `{active}` | `200` with the paused or resumed subscription | 400, 401, 403, `SUBSCRIPTION_NOT_FOUND` 404, 503 |
| `DELETE /api/v1/subscriptions/{subscription_id}` | `204` | 400, 401, 403, `SUBSCRIPTION_NOT_FOUND` 404, 503 |
| `GET /api/v1/notification-preferences` | `200` with `{event_types}` | 401, 403, 503 |
| `PUT /api/v1/notification-preferences` `{event_types}` | `200` with the stored `{event_types}` | 400, 401, 403, 503 |

Rules that clients rely on:

- `target_type` is `line`, `stop` or `trip`; `target_id` is the core id in lower-case UUID form. Notification
  does not check that the id exists in core. An unknown id simply never matches a change.
- One subscription per passenger and target, enforced by a database constraint. Retrying a subscribe is safe:
  it answers `409 SUBSCRIPTION_ALREADY_EXISTS`, which web can show as "already subscribed".
- At most 100 subscriptions per passenger. For that reason the list is not paginated.
- A subscription id of another account answers `404 SUBSCRIPTION_NOT_FOUND`, exactly like an unknown id.
- Every error body is `{"error": {"code", "message", "correlation_id"}}`. Branch on `code`, never on
  `message`.

## Event types of interest

Preferences are the set of event types a passenger wants to hear about. There are no channel preferences,
because delivery is in-app only. A passenger who never set preferences gets all four. An empty list means no
notifications.

| Event type | Core events it will cover (matching is implemented in #43) |
|---|---|
| `delay` | `core.trip.delayed`; `core.disruption.*` with type `delay` |
| `cancellation` | `core.trip.cancelled`, `core.trip.reinstated`; `core.disruption.*` with type `cancellation` |
| `diversion` | `core.trip.diverted`; `core.disruption.*` with type `diversion` |
| `schedule_change` | `core.trip.updated`, `core.trip.withdrawn`, `core.schedule.published`, `core.schedule.withdrawn`, `core.line.updated`, `core.line.deactivated`, `core.stop.updated`, `core.stop.deactivated` |

`core.line.created` and `core.stop.created` concern nothing anyone can be subscribed to yet. `core.trip.scheduled`
does not reach notification (`contracts/README.md`): `core.schedule.published` already covers a schedule publish.
`core.account.deleted` is cleanup, not a notification (ADR-007).

## Data, lifecycle and retention

Notification's own PostgreSQL database (`notification_db`). Migrations live in `notification/migrations/` and
are applied by the one-off `notification-migrate` step (ADR-004).

| Table | Contents | Lifecycle and retention (NFR-DAT-01) |
|---|---|---|
| `processed_events` | Ids of consumed core events, for deduplication | Used by the event consumer (#42) |
| `subscriptions` | One row per passenger and target, with `active` | From subscribe until the passenger removes it (the row is deleted, not kept as history) or the account is deleted. Pausing keeps the row. A subscription to a trip that has run stays until removed. |
| `notification_preferences` | One row per account that has set preferences | Until the account is deleted; replacing overwrites the row. No row means all four event types. |

When an account is deleted, its subscriptions and preferences are deleted too (ADR-007). The consumer of
`core.account.deleted` does this (#42).

## Configuration

| Variable | Purpose |
|---|---|
| `NOTIFICATION_DATABASE_URL` | Application role (`notification_app`), data rights only |
| `NOTIFICATION_MIGRATION_DATABASE_URL` | Migration role, used only by `notification-migrate` |
| `JWT_PUBLIC_KEY` | Core's RS256 public key in PEM form. Must match core's `JWT_PRIVATE_KEY` in every environment. Notification checks it at startup with core's `platform_common.auth`: a missing or placeholder key, or an RSA key under 2048 bits, stops it with an error that names the variable. Run `make dev-keys` for a local pair. |
| `RABBITMQ_URL` | Broker, for the event consumer (#42) |

Database calls use a 2 s connect timeout and a 150 ms statement timeout. When the database is unreachable or
slow, the passenger endpoints answer `503 DEPENDENCY_UNAVAILABLE`, and every other component keeps working.

## Tests

- Unit: `python -m pytest -m "not integration" notification/tests tests/test_auth.py
  tests/test_platform_db.py`.
- Integration, against a real PostgreSQL: `make test-integration` (runs `notification/tests/integration/`
  among others).
- Contract: `python -m pytest tests/test_contracts.py` validates `notification-v1.yaml` and its examples.
  The integration tests validate every response against it.
