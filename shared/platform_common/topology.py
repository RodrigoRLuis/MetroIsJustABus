"""RabbitMQ topology constants.

Single source of truth for exchange names, queue names and routing keys used
across all services.  Import these instead of hard-coding strings.

The topology itself is declared in ``broker/definitions.json`` and loaded by
RabbitMQ at startup.  This module only holds the names so that Python code
(publishers, consumers, tests) can reference them without duplication.
"""


# ── Exchange ────────────────────────────────────────────────────────────────
EXCHANGE = "core.events"
"""Topic exchange where Core publishes all domain events."""

EXCHANGE_TYPE = "topic"

# ── Consumer queues ─────────────────────────────────────────────────────────
TICKETING_QUEUE = "ticketing.events"
NOTIFICATION_QUEUE = "notification.events"

# ── Retry infrastructure ───────────────────────────────────────────────────
# When a consumer nacks a message (requeue=False), the main queue's
# dead-letter-exchange routes it to the retry queue.  After the TTL expires
# the retry queue dead-letters back to the main queue via the default exchange.
# The consumer inspects the ``x-death`` header count and, once the delivery
# limit is reached, publishes the message to the DLQ and acks it.

TICKETING_RETRY_EXCHANGE = "ticketing.retry"
NOTIFICATION_RETRY_EXCHANGE = "notification.retry"

TICKETING_RETRY_QUEUE = "ticketing.events.retry"
NOTIFICATION_RETRY_QUEUE = "notification.events.retry"

# ── Dead-letter queues (messages that exceed the retry limit) ───────────────
TICKETING_DLQ = "ticketing.events.dlq"
NOTIFICATION_DLQ = "notification.events.dlq"

# ── Routing keys ────────────────────────────────────────────────────────────
# Core publishes with keys like ``core.trip.cancelled``,
# ``core.disruption.created``.  Both consumer queues bind with ``core.#``
# to receive every core domain event.
BINDING_KEY = "core.#"

# ── Retry policy ────────────────────────────────────────────────────────────
RETRY_TTL_MS = 5_000
"""Time a message waits in the retry queue before being re-delivered (ms)."""

MAX_DELIVERY_ATTEMPTS = 3
"""After this many total delivery attempts the consumer sends the message to
the dead-letter queue instead of nacking it again."""

# ── Helpers ─────────────────────────────────────────────────────────────────
ALL_QUEUES = (
    TICKETING_QUEUE,
    TICKETING_RETRY_QUEUE,
    TICKETING_DLQ,
    NOTIFICATION_QUEUE,
    NOTIFICATION_RETRY_QUEUE,
    NOTIFICATION_DLQ,
)
"""Every queue in the topology — useful for health checks and tests."""
