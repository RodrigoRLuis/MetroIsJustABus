from typing import Any, Callable


class EventConsumer:
    def __init__(self, process: Callable[[dict[str, Any]], None]):
        self.process = process

    def handle(
        self,
        event: dict[str, Any],
        already_processed: Callable[[str], bool],
        channel: Any = None,
        delivery_tag: Any = None,
    ) -> bool:
        event_id = event["event_id"]
        if already_processed(event_id):
            self._ack(channel, delivery_tag)
            return True
        try:
            self.process(event)
        except Exception:
            self._reject(channel, delivery_tag)
            raise
        self._ack(channel, delivery_tag)
        return True

    @staticmethod
    def _ack(channel: Any, delivery_tag: Any) -> None:
        if channel is not None and delivery_tag is not None:
            channel.basic_ack(delivery_tag=delivery_tag)

    @staticmethod
    def _reject(channel: Any, delivery_tag: Any) -> None:
        if channel is not None and delivery_tag is not None:
            channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
