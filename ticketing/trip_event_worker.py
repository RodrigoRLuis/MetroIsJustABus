import json
import logging
from functools import partial

import pika
from pika.exceptions import AMQPError

from platform_common.db import DependencyUnavailable
from platform_common.events import EventSchemaUnavailableError, EventValidationError
from platform_common.runtime import retry
from ticketing.consumer import EventConsumer, persist_trip_event
from ticketing.trip_read_model import InvalidTripSnapshot

QUEUE = "ticketing.core-events.v1"
BACKOFF = (1, 2, 4, 8)
logger = logging.getLogger(__name__)


def broker_parameters(url):
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = 1
    parameters.stack_timeout = 2
    parameters.blocked_connection_timeout = 2
    parameters.connection_attempts = 1
    return parameters


def handle_delivery(connection, channel, delivery_tag, body, consumer):
    try:
        event = json.loads(body)
        retry(
            partial(consumer.handle, event),
            attempts=len(BACKOFF) + 1,
            delays=BACKOFF,
            retry_on=(DependencyUnavailable,),
            sleep=connection.sleep,
        )
    except EventSchemaUnavailableError:
        raise
    except (UnicodeError, json.JSONDecodeError, EventValidationError, InvalidTripSnapshot) as error:
        channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
        logger.warning("Rejected invalid trip event (%s)", type(error).__name__)
        return
    except DependencyUnavailable:
        channel.basic_nack(delivery_tag=delivery_tag, requeue=True)
        raise

    channel.basic_ack(delivery_tag=delivery_tag)
    logger.info(
        "Processed trip event %s",
        event["event_id"],
        extra={"component": "ticketing", "correlation_id": event["correlation_id"]},
    )


def consume_session(connection, consumer, stop, *, idle_timeout=1, stop_when_idle=False):
    channel = connection.channel()
    channel.queue_declare(queue=QUEUE, passive=True)
    channel.basic_qos(prefetch_count=1)
    for method, _, body in channel.consume(QUEUE, inactivity_timeout=idle_timeout):
        if stop.is_set():
            break
        if method is not None:
            handle_delivery(connection, channel, method.delivery_tag, body, consumer)
        elif stop_when_idle:
            break
    channel.cancel()


def consume_trip_events(database_url, rabbitmq_url, stop):
    parameters = broker_parameters(rabbitmq_url)
    connect = partial(pika.BlockingConnection, parameters)
    consumer = EventConsumer(partial(persist_trip_event, database_url))
    while not stop.is_set():
        try:
            with retry(
                connect,
                attempts=len(BACKOFF) + 1,
                delays=BACKOFF,
                retry_on=(AMQPError, OSError),
                sleep=stop.wait,
            ) as connection:
                consume_session(connection, consumer, stop)
        except (AMQPError, OSError, DependencyUnavailable, EventSchemaUnavailableError) as error:
            logger.warning(
                "Trip event consumer disconnected (%s)",
                type(error).__name__, extra={"component": "ticketing"},
            )
            stop.wait(BACKOFF[-1])
        except Exception as error:
            logger.error(
                "Unexpected trip event consumer failure (%s)",
                type(error).__name__, extra={"component": "ticketing"},
            )
            stop.wait(BACKOFF[-1])
