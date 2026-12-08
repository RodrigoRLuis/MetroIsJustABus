import base64
import json
import os
import time
from typing import Any, Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

from platform_common.events import serialize_event

TICKETING_QUEUE = "ticketing.core-events.v1"
NOTIFICATION_QUEUE = "notification.core-events.v1"
RETRY_SUFFIX = ".retry"
DEAD_LETTER_SUFFIX = ".dlq"

TRIP_CHANGE_EVENTS = (
    "core.trip.updated",
    "core.trip.delayed",
    "core.trip.cancelled",
    "core.trip.diverted",
    "core.trip.withdrawn",
    "core.trip.reinstated",
)

# Each queue is bound to exactly the event types whose contract lists its consumer (x-consumers in
# contracts/events/, TD-013). Notification does not get core.trip.scheduled: a schedule publish
# emits one per generated trip, and that burst must not queue ahead of disruptions.
QUEUE_BINDINGS: dict[str, tuple[str, ...]] = {
    TICKETING_QUEUE: ("core.trip.scheduled", *TRIP_CHANGE_EVENTS),
    NOTIFICATION_QUEUE: (
        "core.stop.created",
        "core.stop.updated",
        "core.stop.deactivated",
        "core.line.created",
        "core.line.updated",
        "core.line.deactivated",
        "core.schedule.published",
        "core.schedule.withdrawn",
        *TRIP_CHANGE_EVENTS,
        "core.disruption.registered",
        "core.disruption.updated",
        "core.disruption.resolved",
        "core.disruption.withdrawn",
        "core.account.deleted",
    ),
}

# Earlier releases bound both queues with this key, so every consumer received every event.
CATCH_ALL = "#"


class ManagementApi(Protocol):
    def queue_arguments(self, queue: str) -> dict[str, Any] | None: ...

    def apply_dead_letter_policy(self, queue: str, exchange: str) -> None: ...


class RabbitMQManagementApi:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        urlopen_fn: Callable[..., Any] = urlopen,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        self.base_url = base_url.rstrip("/")
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        self.authorization = f"Basic {token}"
        self._urlopen = urlopen_fn
        self._sleep = sleep_fn

    @classmethod
    def from_environment(cls) -> "RabbitMQManagementApi":
        management_url = os.getenv("RABBITMQ_MANAGEMENT_URL")
        rabbitmq_url = os.getenv("RABBITMQ_URL")
        if not management_url or not rabbitmq_url:
            raise RuntimeError(
                "RABBITMQ_MANAGEMENT_URL and RABBITMQ_URL are required to declare broker topology"
            )

        parsed = urlsplit(rabbitmq_url)
        if not parsed.username or parsed.password is None:
            raise RuntimeError("RABBITMQ_URL must include RabbitMQ credentials")

        return cls(
            management_url,
            unquote(parsed.username),
            unquote(parsed.password),
        )

    def queue_arguments(self, queue: str) -> dict[str, Any] | None:
        result = self._request(
            "GET",
            f"queues/%2F/{quote(queue, safe='')}",
            allow_not_found=True,
        )
        return None if result is None else result["arguments"]

    def apply_dead_letter_policy(self, queue: str, exchange: str) -> None:
        consumer = queue.split(".", 1)[0]
        self._request(
            "PUT",
            f"policies/%2F/{quote(f'core-{consumer}-dead-letter', safe='')}",
            {
                "pattern": f"^{queue}$",
                "definition": {"dead-letter-exchange": exchange},
                "priority": 0,
                "apply-to": "queues",
            },
        )

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        allow_not_found: bool = False,
    ) -> Any:
        encoded_body = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            f"{self.base_url}/{path}",
            data=encoded_body,
            headers={
                "Authorization": self.authorization,
                "Content-Type": "application/json",
            },
            method=method,
        )
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with self._urlopen(request, timeout=5) as response:
                    response_body = response.read()
                return json.loads(response_body) if response_body else None
            except HTTPError as error:
                if allow_not_found and error.code == 404:
                    return None
                if 400 <= error.code < 500 and error.code != 429:
                    raise RuntimeError(
                        f"RabbitMQ Management API rejected {method} {path} "
                        f"with HTTP {error.code}"
                    ) from error
                last_error = error
            except (URLError, TimeoutError, OSError) as error:
                last_error = error

            if attempt < 2:
                self._sleep(0.25 * (2**attempt))

        raise RuntimeError(
            f"RabbitMQ Management API request {method} {path} failed after 3 attempts"
        ) from last_error


class EventPublisher:
    exchange = "core.events.v1"
    bindings = QUEUE_BINDINGS

    def __init__(self, connection: Any, management_api: ManagementApi | None = None):
        self.connection = connection
        self.management_api = management_api
        self._channel: Any = None
        self._declared = False

    def declare_topology(self) -> None:
        """Declare exchange, durable queues and their bindings; safe to repeat."""
        management_api = self.management_api or RabbitMQManagementApi.from_environment()
        queues = [
            name
            for primary_queue in self.bindings
            for name in (
                primary_queue,
                f"{primary_queue}{RETRY_SUFFIX}",
                f"{primary_queue}{DEAD_LETTER_SUFFIX}",
            )
        ]
        for queue in queues:
            arguments = management_api.queue_arguments(queue) or {}
            if arguments.get("x-queue-type") == "classic":
                arguments = {
                    name: value
                    for name, value in arguments.items()
                    if name != "x-queue-type"
                }
            if arguments:
                raise RuntimeError(
                    f"RabbitMQ queue {queue!r} has declaration arguments incompatible with "
                    f"Core's topology: {arguments!r}. "
                    "Stop Core and both consumers, safely drain or export "
                    "its messages, then recreate the queue manually; no queue was changed."
                )

        channel = self.channel()
        channel.exchange_declare(exchange=self.exchange, exchange_type="topic", durable=True)
        for queue in self.bindings:
            consumer = queue.split(".", 1)[0]
            channel.exchange_declare(
                exchange=f"{consumer}.retry",
                exchange_type="fanout",
                durable=True,
            )
            channel.exchange_declare(
                exchange=f"{consumer}.dead-letter",
                exchange_type="fanout",
                durable=True,
            )

        for queue, event_types in self.bindings.items():
            consumer = queue.split(".", 1)[0]
            retry_exchange = f"{consumer}.retry"
            dead_letter_exchange = f"{consumer}.dead-letter"
            channel.queue_declare(queue=queue, durable=True)
            retry_queue = f"{queue}{RETRY_SUFFIX}"
            dead_letter_queue = f"{queue}{DEAD_LETTER_SUFFIX}"
            channel.queue_declare(queue=retry_queue, durable=True)
            channel.queue_bind(queue=retry_queue, exchange=retry_exchange, routing_key="")
            channel.queue_declare(queue=dead_letter_queue, durable=True)
            channel.queue_bind(
                queue=dead_letter_queue,
                exchange=dead_letter_exchange,
                routing_key="",
            )
            self._remove_catch_all(queue)
            for event_type in event_types:
                channel.queue_bind(queue=queue, exchange=self.exchange, routing_key=event_type)
            management_api.apply_dead_letter_policy(queue, dead_letter_exchange)
        self._declared = True

    def _remove_catch_all(self, queue: str) -> None:
        # A separate channel, because a broker may close a channel with 404 NOT_FOUND when the
        # binding to remove does not exist; that only means there is nothing left to clean up.
        channel = self.connection.channel()
        try:
            channel.queue_unbind(queue=queue, exchange=self.exchange, routing_key=CATCH_ALL)
        except Exception as error:
            if getattr(error, "reply_code", None) != 404:
                raise
        finally:
            if channel.is_open:
                channel.close()

    def channel(self) -> Any:
        if self._channel is None:
            self._channel = self.connection.channel()
            # Publisher confirms: basic_publish returns only once the broker has the message.
            self._channel.confirm_delivery()
        return self._channel

    def publish(self, event: dict[str, Any]) -> None:
        body = serialize_event(event)
        if not self._declared:
            self.declare_topology()
        self.channel().basic_publish(
            exchange=self.exchange,
            routing_key=event["event_type"],
            body=body,
            properties=self._properties(),
        )

    @staticmethod
    def _properties() -> Any:
        try:
            import pika
            return pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=os.getenv("PUBLISHER_MESSAGE_ID"),
            )
        except ImportError:
            return None
