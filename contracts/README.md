# Contracts

Machine-readable interfaces between the components (NFR-COM-03). Components never reach each other's
databases; they use only what is described here. Change a contract before you change a producer or
consumer, and coordinate breaking changes with the owner of every consumer.

## Layout

| Path | Contents |
|------|----------|
| `openapi/core-v1.yaml` | HTTP API of core (OpenAPI 3.1). Every core endpoint; `x-implemented` and `x-feature` say which feature implements it. |
| `openapi/notification-v1.yaml` | HTTP API of notification (OpenAPI 3.1): health, version, the passenger's subscriptions and notification preferences (FEAT-NOT-02), and the passenger's notification history (FEAT-NOT-06). |
| `openapi/ticketing-v1.yaml`, `openapi/web-backend-v1.yaml` | HTTP APIs of the other components (health and version so far). |
| `schemas/common-v1.schema.json` | Shared value types: UUID, UTC instant, date, local time (`00:00` to `47:59`), days of week. |
| `schemas/error-v1.schema.json` | Error body of every component: `error.code`, `error.message`, `error.correlation_id`. |
| `schemas/trip-v1.schema.json` | Trip snapshot, returned by the trip endpoints and carried by every trip event. |
| `schemas/trip-event-data-v1.schema.json` | Trip snapshot plus the optional `cause_disruption_id`; data of `core.trip.*`. |
| `schemas/stop-v1.schema.json`, `schemas/line-v1.schema.json` | Stop and Line (with stop sequence) snapshots of the v1 network events, kept until notification has moved to v2. |
| `schemas/stop-v2.schema.json`, `schemas/line-v2.schema.json` | Stop (coordinates required) and Line (each stop with `travel_minutes`) snapshots: bodies of the stop and line endpoints and data of the v2 `core.stop.*` and `core.line.*` events. |
| `schemas/schedule-summary-v1.schema.json` | Schedule without its trips, with `outdated`: data of the v1 schedule events, kept until notification has moved to v2. |
| `schemas/schedule-summary-v2.schema.json` | Schedule without its trips: body of the schedule endpoints and data of the v2 `core.schedule.*` events. |
| `schemas/disruption-v1.schema.json` | Disruption with expanded `line_ids`, `stop_ids`, `trip_ids`. |
| `schemas/account-deleted-v1.schema.json` | Data of `core.account.deleted`. |
| `events/core-event-v1.schema.json` | Shared event envelope: `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id`, `data`. |
| `events/<event_type>-v<N>.schema.json` | One schema per event type and version (`core.stop.*`, `core.line.*` and `core.schedule.*` have v1 and v2): the envelope with a constant `event_type` and its `data` schema, the consumers (`x-consumers`), their queues (`x-queues`) and one example. |
| `tokens/access-token-v1.schema.json` | Claims of the RS256 access token core issues (ADR-005). |

Each data schema is defined once in `schemas/` and referenced by relative `$ref` from both the OpenAPI
document and the event schemas, so an endpoint and an event about the same entity cannot drift apart.
Every schema carries `examples`, and `tests/test_contracts.py` validates every document and every example.

## Versioning

- Adding an optional event field keeps `event_version`. Consumers must ignore fields they do not know.
- A breaking event change (removing or renaming a field, making a field required, changing its type or
  enum, or tightening a constraint) bumps `event_version` and adds a new
  `<event_type>-v<N>.schema.json`. Keep the prior versioned schema until every consumer has moved.
- CI compares changed event schemas, including referenced data schemas, with the pull request base
  revision. A breaking change under an unchanged event version fails the compatibility check. CI sets
  `EVENT_CONTRACT_BASE_REF` to that revision (and fails if it is unset when `CI=true`); local runs
  default to the `git merge-base` with `origin/main` (or `main`) and fail if neither resolves.
- Breaking HTTP changes use a new `/api/v2/` path and `core-v2.yaml`; breaking token changes use a
  new `access-token-v2.schema.json`. Keep each old version until its consumers have moved.
- `contracts/openapi/notification-v1.yaml` returns stored snapshots of `trip-event-data-v1`,
  `disruption-v1`, `schedule-summary-v1`, `schedule-summary-v2`, `line-v1`, `line-v2`, `stop-v1` and `stop-v2`
  in its notification history, and never rewrites them. Before a breaking change to one of these, coordinate
  with the notification owner.
- Delivery is at-least-once and possibly out of order. Consumers deduplicate on `event_id` and replace
  their copy only when the snapshot's `updated_at` is newer.

## Runtime event validation

Core validates events before outbox persistence and serialization/publication. Ticketing and Notification
validate incoming events before deduplication or processing, and accept only event types assigned to
them by `x-consumers`. All three backend images include the canonical `contracts/` tree at `/app/contracts`
and the pinned JSON Schema and date-time format validators.

After building the images, verify that each can load and validate a catalogued event with:

```text
python tests/smoke_event_contract_images.py
```

## Event types and queue bindings

Core publishes to the topic exchange `core.events.v1` with the event type as routing key. Each consumer
queue is bound to exactly the event types it needs (TD-013); `core/messaging.py` declares these bindings
and a test checks them against the `x-consumers` lists.

| Event type | `ticketing.core-events.v1` | `notification.core-events.v1` |
|------------|:--------------------------:|:-----------------------------:|
| `core.stop.created`, `core.stop.updated`, `core.stop.deactivated` | | yes |
| `core.line.created`, `core.line.updated`, `core.line.deactivated` | | yes |
| `core.schedule.published`, `core.schedule.withdrawn` | | yes |
| `core.trip.scheduled` | yes | |
| `core.trip.updated`, `core.trip.delayed`, `core.trip.cancelled`, `core.trip.diverted`, `core.trip.withdrawn`, `core.trip.reinstated` | yes | yes |
| `core.disruption.registered`, `core.disruption.updated`, `core.disruption.resolved`, `core.disruption.withdrawn` | | yes |
| `core.account.deleted` | | yes |

Notification does not receive `core.trip.scheduled`: a schedule publish produces one such event per
generated trip, and that burst must not queue ahead of disruption events.
