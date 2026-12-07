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
| `schemas/stop-v1.schema.json`, `schemas/line-v1.schema.json` | Stop and Line (with stop sequence) snapshots. |
| `schemas/schedule-summary-v1.schema.json` | Schedule without its trips. |
| `schemas/disruption-v1.schema.json` | Disruption with expanded `line_ids`, `stop_ids`, `trip_ids`. |
| `schemas/account-deleted-v1.schema.json` | Data of `core.account.deleted`. |
| `events/core-event-v1.schema.json` | Shared event envelope: `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id`, `data`. |
| `events/<event_type>-v1.schema.json` | One schema per event type: the envelope with a constant `event_type` and its `data` schema, the consumers (`x-consumers`), their queues (`x-queues`) and one example. |
| `tokens/access-token-v1.schema.json` | Claims of the RS256 access token core issues (ADR-005). |

Each data schema is defined once in `schemas/` and referenced by relative `$ref` from both the OpenAPI
document and the event schemas, so an endpoint and an event about the same entity cannot drift apart.
Every schema carries `examples`, and `tests/test_contracts.py` validates every document and every example.

## Versioning

- Adding an optional field keeps the version. Consumers must ignore fields they do not know.
- Any other change (removing or renaming a field, making a field required, changing a type or meaning)
  bumps the version: `event_version` and a new `<event_type>-v2.schema.json` for events, a new
  `/api/v2/` path and `core-v2.yaml` for HTTP, a new `access-token-v2.schema.json` for tokens. The old
  version stays until every consumer has moved.
- Delivery is at-least-once and possibly out of order. Consumers deduplicate on `event_id` and replace
  their copy only when the snapshot's `updated_at` is newer.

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
