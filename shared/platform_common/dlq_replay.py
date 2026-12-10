"""List or replay the events in one consumer's dead-letter queue (add-broker-observability TD-008).

Run from the core image, which has pika and the broker URL:

    docker compose run --rm core-worker \\
        python -m platform_common.dlq_replay --consumer notification
    docker compose run --rm core-worker \\
        python -m platform_common.dlq_replay --consumer notification --replay [--event-id <id>]

Without --replay it only lists, and the DLQ keeps every message in its order. A replayed event
goes through the default exchange to `<consumer>.core-events.v1` only: through `core.events.v1`
a trip event would reach the other consumer again. It keeps its body and identity but loses
`retry_count` and the dead-letter history (the broker already removed `expiration` when it
dead-lettered the message), so it gets the consumer's full retry budget again. A DLQ message is
acknowledged (removed) only after the broker confirms its replay. A replay confirmed just before a
crash may be replayed twice, which the consumer absorbs by deduplicating on `event_id` (NFR-COM-06).
"""

import argparse
import json
import logging
import re
import sys
from collections.abc import Callable
from typing import Any

import pika
from pika.exceptions import AMQPError, ChannelClosedByBroker

from platform_common.runtime import configure_logging, required_env

COMPONENT = "dlq-replay"
# Same limits as core's dispatcher (add-event-delivery-retries TD-003). No retry: the operator
# runs the tool again.
SOCKET_TIMEOUT_SECONDS = 2.0
BLOCKED_CONNECTION_TIMEOUT_SECONDS = 30
RETRY_COUNT_HEADER = "retry_count"
DEAD_LETTER_HEADER_PREFIXES = ("x-death", "x-first-death-", "x-last-death-")
CONSUMER_NAME = re.compile(r"[a-z][a-z0-9-]*")

logger = logging.getLogger(COMPONENT)


class UnknownConsumerError(ValueError):
    """The consumer has no dead-letter queue in the broker topology."""


class ReplayError(RuntimeError):
    """The broker did not take a replayed event; it is still in the dead-letter queue."""

    def __init__(self, event_id: str):
        super().__init__(
            f"replay of event {event_id} was not confirmed; it stays in the dead-letter queue"
        )
        self.event_id = event_id


def primary_queue(consumer: str) -> str:
    return f"{consumer}.core-events.v1"


def dead_letter_queue(consumer: str) -> str:
    return f"{primary_queue(consumer)}.dlq"


def replay_properties(original: Any) -> pika.BasicProperties:
    """The original message's identity, without expiration, retry count or dead-letter history."""
    headers = {
        name: value
        for name, value in (getattr(original, "headers", None) or {}).items()
        if name != RETRY_COUNT_HEADER and not name.startswith(DEAD_LETTER_HEADER_PREFIXES)
    }
    return pika.BasicProperties(
        content_type=getattr(original, "content_type", None),
        delivery_mode=2,
        message_id=getattr(original, "message_id", None),
        correlation_id=getattr(original, "correlation_id", None),
        headers=headers or None,
    )


def describe(properties: Any, body: bytes) -> dict[str, Any]:
    """What an operator needs to decide on a dead-lettered event, without the event's data."""
    try:
        event = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        event = {}
    if not isinstance(event, dict):
        event = {}
    headers = getattr(properties, "headers", None) or {}
    deaths = headers.get("x-death") or []
    reason = headers.get("x-first-death-reason") or (deaths[0].get("reason") if deaths else None)
    if isinstance(reason, bytes):
        reason = reason.decode()
    message_id = getattr(properties, "message_id", None)
    correlation_id = getattr(properties, "correlation_id", None)
    return {
        "event_id": str(event.get("event_id") or message_id or ""),
        "event_type": event.get("event_type", ""),
        "correlation_id": event.get("correlation_id") or correlation_id or "",
        "retry_count": headers.get(RETRY_COUNT_HEADER, 0),
        "dead_letter_reason": reason or "",
    }


def run(
    channel: Any,
    consumer: str,
    *,
    replay: bool,
    event_id: str | None = None,
    out: Callable[[str], None] = print,
) -> int:
    """List the DLQ, or replay its matching events; returns how many were replayed.

    Reads at most the messages the DLQ held at the start, so it never loops on messages that
    arrive meanwhile. Messages it does not acknowledge go back to the DLQ, in their order, when
    the caller closes the channel.
    """
    if not CONSUMER_NAME.fullmatch(consumer):
        raise UnknownConsumerError(consumer)
    queue = dead_letter_queue(consumer)
    try:
        declared = channel.queue_declare(queue=queue, passive=True)
    except ChannelClosedByBroker as error:
        raise UnknownConsumerError(consumer) from error
    if replay:
        channel.confirm_delivery()

    replayed = 0
    for _ in range(declared.method.message_count):
        method, properties, body = channel.basic_get(queue=queue, auto_ack=False)
        if method is None:
            break
        info = describe(properties, body)
        if not replay:
            out(json.dumps(info, separators=(",", ":")))
            continue
        if event_id is not None and info["event_id"] != event_id:
            continue
        try:
            channel.basic_publish(
                exchange="",
                routing_key=primary_queue(consumer),
                body=body,
                properties=replay_properties(properties),
                mandatory=True,
            )
        except AMQPError as error:
            # Covers a nack, a return (unroutable) and a connection lost before the confirm.
            raise ReplayError(info["event_id"]) from error
        channel.basic_ack(delivery_tag=method.delivery_tag)
        replayed += 1
        logger.info(
            f"replayed {info['event_type']} {info['event_id']} to {primary_queue(consumer)}",
            extra={"component": COMPONENT, "correlation_id": info["correlation_id"]},
        )
    return replayed


def broker_parameters(url: str) -> pika.URLParameters:
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = SOCKET_TIMEOUT_SECONDS
    parameters.blocked_connection_timeout = BLOCKED_CONNECTION_TIMEOUT_SECONDS
    parameters.connection_attempts = 1
    return parameters


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m platform_common.dlq_replay",
        description="List or replay the events in one consumer's dead-letter queue.",
    )
    parser.add_argument("--consumer", required=True, help="ticketing or notification")
    parser.add_argument("--replay", action="store_true", help="replay instead of only listing")
    parser.add_argument("--event-id", help="with --replay: replay only this event")
    arguments = parser.parse_args(argv)
    if arguments.event_id and not arguments.replay:
        parser.error("--event-id needs --replay")
    return arguments


def main(argv: list[str], connect: Callable[[str], Any] | None = None) -> int:
    arguments = parse_args(argv)
    configure_logging(COMPONENT)
    # pika logs every connection step at INFO; the operator needs only the tool's own lines.
    logging.getLogger("pika").setLevel(logging.WARNING)
    extra = {"component": COMPONENT, "correlation_id": ""}
    dlq = dead_letter_queue(arguments.consumer)
    connect = connect or (lambda url: pika.BlockingConnection(broker_parameters(url)))
    try:
        connection = connect(required_env("RABBITMQ_URL"))
    except AMQPError as error:
        # The error type only: the URL carries the broker password.
        name = type(error).__name__
        logger.error(f"broker unreachable ({name}); nothing was changed", extra=extra)
        return 1
    try:
        count = run(
            connection.channel(),
            arguments.consumer,
            replay=arguments.replay,
            event_id=arguments.event_id,
        )
    except UnknownConsumerError:
        logger.error(f"no dead-letter queue for consumer {arguments.consumer!r}", extra=extra)
        return 2
    except ReplayError as error:
        logger.error(str(error), extra=extra)
        return 1
    finally:
        try:
            connection.close()
        except AMQPError:
            pass
    if arguments.replay:
        logger.info(f"replayed {count} event(s) from {dlq}", extra=extra)
        if arguments.event_id and count == 0:
            logger.error(f"event {arguments.event_id} is not in {dlq}", extra=extra)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
