from typing import Any, Callable

from platform_common.events import validate_event


class EventConsumer:
    def __init__(self, process: Callable[[dict[str, Any]], None]):
        self.process = process

    def handle(self, event: dict[str, Any], already_processed: Callable[[str], bool]) -> bool:
        validate_event(event, consumer="notification")
        event_id = event["event_id"]
        if already_processed(event_id):
            return True
        self.process(event)
        return True
