from psycopg.types.json import Jsonb

from platform_common import db


def upsert_trip(connection, snapshot):
    connection.execute(
        """
        INSERT INTO trip_read_model (trip_id, payload, source_occurred_at)
        VALUES (%s, %s, %s)
        ON CONFLICT (trip_id) DO UPDATE
        SET payload = EXCLUDED.payload, source_occurred_at = EXCLUDED.source_occurred_at
        WHERE trip_read_model.source_occurred_at < EXCLUDED.source_occurred_at
        """,
        (snapshot.trip_id, Jsonb(snapshot.payload), snapshot.source_occurred_at),
    )


def apply_trip_event(database_url, event_id, snapshot):
    with db.connect(database_url, "ticketing", statement_timeout_ms=2000) as connection:
        claimed = connection.execute(
            """
            INSERT INTO processed_events (event_id) VALUES (%s)
            ON CONFLICT (event_id) DO NOTHING
            RETURNING event_id
            """,
            (event_id,),
        ).fetchone()
        if claimed is not None:
            upsert_trip(connection, snapshot)
