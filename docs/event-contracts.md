# Event Contracts and Versioning Specification

This document defines the contract specification and versioning policies for all domain events
published by the Core Backend and consumed by the Ticketing and Notification services via RabbitMQ.

> **Requirements:** NFR-COM-03, NFR-COM-08, NFR-TST-04

---

## 1. Overview & Architecture

In accordance with system boundaries (`openspec/config.yaml`):
- **Core Backend** is the sole event producer.
- Events are emitted asynchronously via the Outbox pattern to the durable topic exchange `core.events`.
- Events are distributed to consumer queues (`ticketing.events` and `notification.events`) using topic routing keys following the pattern `<component>.<entity>.<past-verb>` (e.g. `core.trip.cancelled`).
- Every event is structured into a standard **Envelope** wrapping a type-specific domain **Payload** (`data`).

```
┌─────────────────────────────────────────────────────────────────┐
│                          Event Envelope                         │
│                                                                 │
│  event_id: UUIDv4                                               │
│  event_type: "core.<entity>.<past-verb>"                        │
│  event_version: integer (starts at 1)                           │
│  occurred_at: ISO 8601 UTC timestamp                            │
│  producer: "core"                                               │
│  correlation_id: string (propagated from causal request)        │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │                     data: object                          │  │
│  │             (Domain payload validated against             │  │
│  │          contracts/events/<event_type>-v<ver>.schema.json)│  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Event Versioning Rules

All events follow semantic versioning rules at the schema level:

### 2.1 Backward-Compatible Changes (Version remains `1`)
A change is backward-compatible if existing consumers continue to parse and process the event without modification.
- **Allowed within the same `event_version`:**
  - Adding a new **optional** field to the `data` payload.
  - Adding a new distinct `event_type` to the system (consumers ignore unknown events).
- Consumers **must not** break when unexpected optional fields appear (unless strict validation is explicitly required during contract tests).

### 2.2 Breaking Changes (Requires `event_version = 2`)
Any breaking change requires:
1. Bumping `event_version` to `2` (e.g., `event_version: 2`).
2. Creating a new schema file: `contracts/events/<event_type>-v2.schema.json`.
3. Updating producer and consumers in coordinated fashion or supporting dual-publishing during transition.
- **Breaking changes include:**
  - Removing an existing field from `data`.
  - Renaming an existing field.
  - Changing the data type of an existing field (e.g., changing `delay_seconds` from `integer` to `string`).
  - Adding a new **mandatory** (`required`) field that older producers do not supply or older consumers cannot interpret.
  - Narrowing permitted value enums.

---

## 3. Event Catalog

The table below lists all domain events defined in `contracts/events/`:

| Event Type | Routing Key | Producer | Consumers | Description | Schema File |
|---|---|---|---|---|---|
| `core.trip.created` | `core.trip.created` | Core | Ticketing, Notification | A new scheduled trip was created | [`core.trip.created-v1.schema.json`](../contracts/events/core.trip.created-v1.schema.json) |
| `core.trip.updated` | `core.trip.updated` | Core | Ticketing, Notification | Trip attributes (e.g. capacity) changed | [`core.trip.updated-v1.schema.json`](../contracts/events/core.trip.updated-v1.schema.json) |
| `core.trip.cancelled` | `core.trip.cancelled` | Core | Ticketing, Notification | Trip cancelled due to disruption or fault | [`core.trip.cancelled-v1.schema.json`](../contracts/events/core.trip.cancelled-v1.schema.json) |
| `core.trip.delayed` | `core.trip.delayed` | Core | Ticketing, Notification | Trip delayed with updated ETA | [`core.trip.delayed-v1.schema.json`](../contracts/events/core.trip.delayed-v1.schema.json) |
| `core.disruption.created` | `core.disruption.created` | Core | Notification, Ticketing | Disruption registered affecting lines/stops | [`core.disruption.created-v1.schema.json`](../contracts/events/core.disruption.created-v1.schema.json) |
| `core.disruption.updated` | `core.disruption.updated` | Core | Notification | Disruption details modified | [`core.disruption.updated-v1.schema.json`](../contracts/events/core.disruption.updated-v1.schema.json) |
| `core.disruption.resolved` | `core.disruption.resolved` | Core | Notification | Disruption resolved | [`core.disruption.resolved-v1.schema.json`](../contracts/events/core.disruption.resolved-v1.schema.json) |
| `core.disruption.withdrawn` | `core.disruption.withdrawn` | Core | Notification | Disruption withdrawn (false alert) | [`core.disruption.withdrawn-v1.schema.json`](../contracts/events/core.disruption.withdrawn-v1.schema.json) |
| `core.stop.created` | `core.stop.created` | Core | Notification | New stop added to network | [`core.stop.created-v1.schema.json`](../contracts/events/core.stop.created-v1.schema.json) |
| `core.stop.updated` | `core.stop.updated` | Core | Notification | Stop details updated | [`core.stop.updated-v1.schema.json`](../contracts/events/core.stop.updated-v1.schema.json) |
| `core.stop.deactivated` | `core.stop.deactivated` | Core | Notification | Stop temporarily/permanently deactivated | [`core.stop.deactivated-v1.schema.json`](../contracts/events/core.stop.deactivated-v1.schema.json) |
| `core.line.created` | `core.line.created` | Core | Notification | New line created | [`core.line.created-v1.schema.json`](../contracts/events/core.line.created-v1.schema.json) |
| `core.line.updated` | `core.line.updated` | Core | Notification | Line route or details updated | [`core.line.updated-v1.schema.json`](../contracts/events/core.line.updated-v1.schema.json) |
| `core.line.deactivated` | `core.line.deactivated` | Core | Notification | Line deactivated | [`core.line.deactivated-v1.schema.json`](../contracts/events/core.line.deactivated-v1.schema.json) |
| `core.schedule.updated` | `core.schedule.updated` | Core | Notification | Schedule changed for a line | [`core.schedule.updated-v1.schema.json`](../contracts/events/core.schedule.updated-v1.schema.json) |

---

## 4. How Services Validate Contracts

All services share the validation functions provided in `platform_common.contracts`:

```python
from platform_common.contracts import validate_event, ContractValidationError

# In Core (Producer outbox dispatcher):
try:
    validate_event(event)
    publisher.publish(event)
except ContractValidationError as exc:
    logger.error("Outbox event violates contract", exc_info=exc)
    # Do not publish malformed events to broker

# In Notification / Ticketing (Consumer worker):
try:
    validate_event(received_event)
    process_domain_event(received_event)
except ContractValidationError as exc:
    logger.warning("Received malformed event, dead-lettering", exc_info=exc)
    # Reject message to DLQ or dead-letter exchange
```

---

## 5. Contract Verification in CI

The contract suite in `tests/test_contracts.py` automatically checks:
1. Every JSON Schema conforms to JSON Schema Draft 2020-12 standards.
2. Every schema file exists and corresponds to a recognized system event type.
3. Realistic sample events for every single event type pass validation.
4. Missing envelope fields, missing payload fields, invalid types, and version mismatches are caught and rejected.
5. Breaking changes fail under v1 rules.
