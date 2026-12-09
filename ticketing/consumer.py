from typing import Any, Callable

from platform_common.events import validate_event
from ticketing.trip_read_model import read_model_row
from ticketing.trip_snapshot_repository import apply_trip_event


class EventConsumer:
    def __init__(self, process: Callable[[dict[str, Any]], None]):
        self.process = process

    def handle(
        self, event: dict[str, Any], already_processed: Callable[[str], bool] | None = None,
    ) -> bool:
        validate_event(event, consumer="ticketing")
        if already_processed is not None and already_processed(event["event_id"]):
            return True
        self.process(event)
        return True


def persist_trip_event(database_url, event):
    apply_trip_event(database_url, event["event_id"], read_model_row(event["data"]))
