from contextlib import contextmanager

from psycopg.types.json import Jsonb

from ticketing.catalogue_repository import ticketing_connection


class OccupancyRepository:
    def __init__(self, url):
        self.url = url

    def trip(self, trip_id):
        with ticketing_connection(self.url) as conn:
            return self._trip(conn, trip_id)

    def retain_trip(self, snapshot):
        with ticketing_connection(self.url) as conn:
            conn.execute(
                """
                INSERT INTO trip_read_model (trip_id, payload, source_occurred_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (trip_id) DO UPDATE
                SET payload = EXCLUDED.payload, source_occurred_at = EXCLUDED.source_occurred_at
                WHERE trip_read_model.source_occurred_at < EXCLUDED.source_occurred_at
                """,
                (snapshot.trip_id, Jsonb(snapshot.payload), snapshot.source_occurred_at),
            )
            return self._trip(conn, snapshot.trip_id)

    @staticmethod
    def _trip(conn, trip_id):
        return conn.execute(
            "SELECT payload, source_occurred_at FROM trip_read_model WHERE trip_id = %s",
            (trip_id,),
        ).fetchone()

    def projected_boardings(self, trip_id):
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                """
                SELECT count(validation_id) AS boardings, max(observed_at) AS observed_at
                FROM trip_occupancy_observations WHERE trip_id = %s
                """,
                (trip_id,),
            ).fetchone()

    def history(self, trip_id, start, end):
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                """
                SELECT observed_at, occupancy, capacity
                FROM trip_occupancy_observations
                WHERE trip_id = %s
                  AND observed_at >= COALESCE(%s::timestamptz, '-infinity')
                  AND observed_at < COALESCE(%s::timestamptz, 'infinity')
                ORDER BY observed_at, version
                """,
                (trip_id, start, end),
            ).fetchall()

    def pending_validations(self, limit, after):
        validated_at, validation_id = after
        with ticketing_connection(self.url) as conn:
            return conn.execute(
                """
                SELECT v.validation_id, v.validated_at
                FROM validations v
                WHERE v.decision = 'accepted'
                  AND (%s::timestamptz IS NULL OR (v.validated_at, v.validation_id) > (%s, %s))
                  AND NOT EXISTS (
                    SELECT 1 FROM trip_occupancy_observations o
                    WHERE o.validation_id = v.validation_id
                  )
                ORDER BY v.validated_at, v.validation_id
                LIMIT %s
                """,
                (validated_at, validated_at, validation_id, limit),
            ).fetchall()

    @contextmanager
    def projection_transaction(self):
        with ticketing_connection(self.url) as conn:
            yield OccupancyProjectionRepository(conn)


class OccupancyProjectionRepository:
    def __init__(self, conn):
        self.conn = conn

    def lock_trip_for_boarding(self, validation_id):
        return self.conn.execute(
            """
            SELECT t.trip_id, t.payload
            FROM trip_read_model t
            JOIN validations v USING (trip_id)
            WHERE v.validation_id = %s AND v.decision = 'accepted'
            FOR NO KEY UPDATE OF t
            """,
            (validation_id,),
        ).fetchone()

    def progress(self, trip_id, validation_id):
        return self.conn.execute(
            """
            SELECT count(validation_id) AS boardings,
                   coalesce(max(version), 0) AS version,
                   coalesce(bool_or(validation_id = %s), false) AS applied
            FROM trip_occupancy_observations WHERE trip_id = %s
            """,
            (validation_id, trip_id),
        ).fetchone()

    def append_boarding(self, trip_id, validation_id, version, estimate, capacity):
        self.conn.execute(
            """
            INSERT INTO trip_occupancy_observations
                (trip_id, validation_id, version, observed_at, occupancy, capacity)
            VALUES (%s, %s, %s, clock_timestamp(), %s, %s)
            """,
            (trip_id, validation_id, version, estimate, capacity),
        )
