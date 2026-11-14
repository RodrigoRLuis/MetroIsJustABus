from typing import Any


class Inbox:
    def __init__(self, connection: Any):
        self.connection = connection

    def already_processed(self, event_id: str) -> bool:
        self.connection.execute("SELECT 1 FROM processed_events WHERE event_id = %s", (event_id,))
        return self.connection.fetchone() is not None

    def record(self, event_id: str) -> None:
        self.connection.execute(
            "INSERT INTO processed_events (event_id) VALUES (%s) ON CONFLICT (event_id) DO NOTHING",
            (event_id,),
        )
