from typing import Any, Callable


class EventConsumer:
    def __init__(self, process: Callable[[dict[str, Any]], None]):
        self.process = process

    def handle(self, event: dict[str, Any], already_processed: Callable[[str], bool]) -> bool:
        event_id = event["event_id"]
        if already_processed(event_id):
            return True
        self.process(event)
        return True
