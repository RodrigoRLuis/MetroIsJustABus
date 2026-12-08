"""Insert core rows directly, for tests of the schema and of the trip read endpoints.

Trip generation is FEAT-CORE-04; until then tests seed trips with explicit UTC instants, as the spec
scenarios state them.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

import psycopg

DEFAULT_DAYS = (1, 2, 3, 4, 5)


def minutes(local_time: str) -> int:
    hours, mins = local_time.split(":")
    return int(hours) * 60 + int(mins)


def instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def insert_stop(connection: psycopg.Connection, name: str = "Stop") -> str:
    row = connection.execute(
        "INSERT INTO stops (name, latitude, longitude) VALUES (%s, 38.7, -9.1) RETURNING id",
        (name,),
    ).fetchone()
    return str(row[0])


def insert_line(
    connection: psycopg.Connection,
    stop_ids: list[str],
    code: str | None = None,
    travel_minutes: list[int] | None = None,
) -> str:
    """Insert a line; travel_minutes defaults to 5 minutes between consecutive stops."""
    row = connection.execute(
        "INSERT INTO lines (code, name) VALUES (%s, %s) RETURNING id",
        (code or uuid.uuid4().hex[:8], "Test line"),
    ).fetchone()
    line_id = str(row[0])
    times = travel_minutes or [5 * index for index in range(len(stop_ids))]
    for sequence, (stop_id, minutes_from_start) in enumerate(zip(stop_ids, times), start=1):
        connection.execute(
            "INSERT INTO line_stops (line_id, sequence, stop_id, travel_minutes)"
            " VALUES (%s, %s, %s, %s)",
            (line_id, sequence, stop_id, minutes_from_start),
        )
    return line_id


def insert_schedule(
    connection: psycopg.Connection,
    line_id: str,
    *,
    status: str = "draft",
    days_of_week: tuple[int, ...] = DEFAULT_DAYS,
    valid_from: date = date(2026, 12, 1),
    valid_to: date = date(2026, 12, 31),
    priority: int = 0,
    copy_stops: bool = True,
) -> str:
    row = connection.execute(
        "INSERT INTO schedules (line_id, name, status, days_of_week, valid_from, valid_to,"
        " priority) VALUES (%s, 'Test schedule', %s, %s, %s, %s, %s) RETURNING id",
        (line_id, status, list(days_of_week), valid_from, valid_to, priority),
    ).fetchone()
    schedule_id = str(row[0])
    if copy_stops:
        connection.execute(
            "INSERT INTO schedule_stops (schedule_id, sequence, stop_id)"
            " SELECT %s, sequence, stop_id FROM line_stops WHERE line_id = %s",
            (schedule_id, line_id),
        )
    return schedule_id


def insert_schedule_trip(
    connection: psycopg.Connection,
    schedule_id: str,
    *,
    capacity: int = 80,
    local_times: tuple[str, ...] = (),
) -> str:
    row = connection.execute(
        "INSERT INTO schedule_trips (schedule_id, capacity) VALUES (%s, %s) RETURNING id",
        (schedule_id, capacity),
    ).fetchone()
    schedule_trip_id = str(row[0])
    for sequence, local_time in enumerate(local_times, start=1):
        connection.execute(
            "INSERT INTO schedule_trip_stop_times (schedule_trip_id, schedule_id, sequence,"
            " local_minutes) VALUES (%s, %s, %s, %s)",
            (schedule_trip_id, schedule_id, sequence, minutes(local_time)),
        )
    return schedule_trip_id


@dataclass(frozen=True)
class SeededTrip:
    trip_id: str
    line_id: str
    schedule_id: str
    schedule_trip_id: str
    stop_ids: list[str]


def insert_trip(
    connection: psycopg.Connection,
    *,
    schedule_trip_id: str,
    schedule_id: str,
    line_id: str,
    service_day: date,
    stops: list[tuple[str, str, str]],
    capacity: int = 80,
    status: str = "scheduled",
    updated_at: str | None = None,
) -> str:
    """Insert a trip; stops are (stop_id, local_time, scheduled_at UTC) in sequence order."""
    row = connection.execute(
        "INSERT INTO trips (schedule_trip_id, schedule_id, line_id, service_day, status, capacity,"
        " updated_at) VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s, now())) RETURNING id",
        (
            schedule_trip_id,
            schedule_id,
            line_id,
            service_day,
            status,
            capacity,
            instant(updated_at) if updated_at else None,
        ),
    ).fetchone()
    trip_id = str(row[0])
    # Reverse insertion order, so readers must order by sequence themselves.
    for sequence, (stop_id, local_time, scheduled_at) in reversed(
        list(enumerate(stops, start=1))
    ):
        connection.execute(
            "INSERT INTO trip_stop_times (trip_id, sequence, stop_id, local_minutes, scheduled_at,"
            " expected_at) VALUES (%s, %s, %s, %s, %s, %s)",
            (trip_id, sequence, stop_id, minutes(local_time), instant(scheduled_at),
             instant(scheduled_at)),
        )
    return trip_id


def seed_trip(
    connection: psycopg.Connection,
    *,
    service_day: date,
    stop_times: list[tuple[str, str]],
    line_id: str | None = None,
    updated_at: str | None = None,
    capacity: int = 80,
) -> SeededTrip:
    """Create stops, line, published schedule, template trip and one trip; stop_times are
    (local_time, scheduled_at UTC). Pass line_id to add another trip to an existing line."""
    if line_id is None:
        stop_ids = [insert_stop(connection, f"Stop {index}") for index in range(len(stop_times))]
        line_id = insert_line(connection, stop_ids)
    else:
        rows = connection.execute(
            "SELECT stop_id FROM line_stops WHERE line_id = %s ORDER BY sequence", (line_id,)
        )
        stop_ids = [str(row[0]) for row in rows]
    schedule_id = insert_schedule(
        connection,
        line_id,
        status="draft",
        valid_from=service_day,
        valid_to=service_day,
        days_of_week=(service_day.isoweekday(),),
    )
    schedule_trip_id = insert_schedule_trip(
        connection, schedule_id, capacity=capacity, local_times=tuple(t for t, _ in stop_times)
    )
    trip_id = insert_trip(
        connection,
        schedule_trip_id=schedule_trip_id,
        schedule_id=schedule_id,
        line_id=line_id,
        service_day=service_day,
        stops=[(stop_ids[i], local, at) for i, (local, at) in enumerate(stop_times)],
        capacity=capacity,
        updated_at=updated_at,
    )
    return SeededTrip(trip_id, line_id, schedule_id, schedule_trip_id, stop_ids)
