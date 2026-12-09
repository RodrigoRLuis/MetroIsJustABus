import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

from platform_common.runtime import utc_instant
from testsupport.database import migrations_dir
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector
from ticketing.tests.test_occupancy import START, boarding, path, snapshot
from ticketing.trip_read_model import read_model_row

pytestmark = pytest.mark.integration
TERMINAL = START + timedelta(minutes=20)


@pytest.fixture
def repository(database):
    return OccupancyRepository(database.app_url)


@pytest.mark.parametrize(
    ("departure", "arrival"),
    [
        ("2026-12-08T23:55:00Z", "2026-12-09T00:15:00Z"),
        ("2026-10-25T01:45:00+01:00", "2026-10-25T01:15:00+00:00"),
    ],
)
def test_fr_occ_07_terminal_arrival_uses_last_served_stop(
    app, database, repository, departure, arrival,
):
    trip = snapshot()
    trip["service_day"] = departure[:10]
    trip["stops"][0].update(scheduled_at=departure, expected_at=departure)
    trip["stops"][-1].update(
        not_served=True, alternative_stop_id=str(uuid4()),
        scheduled_at=arrival, expected_at=arrival,
    )
    trip["stops"].append({
        **trip["stops"][-1], "alternative_stop_id": None,
        "stop_id": str(uuid4()), "expected_at": "2026-12-12T00:00:00Z", "sequence": 3,
    })
    repository.retain_trip(read_model_row(trip))
    cutoff = datetime.fromisoformat(arrival)
    assert utc_instant(repository.trip(trip["trip_id"])["terminal_at"]) == utc_instant(cutoff)

    before = cutoff - timedelta(microseconds=1)
    boarding(database, trip, validated_at=before)
    OccupancyProjector(repository).project_batch()
    app.config["OCCUPANCY_CLOCK"] = lambda: before
    assert app.test_client().get(path(trip)).json["occupancy"] == 1
    app.config["OCCUPANCY_CLOCK"] = lambda: cutoff
    assert app.test_client().get(path(trip)).json["occupancy"] == 0


def test_fr_occ_07_current_occupancy_is_zero_at_terminal(app, headers, database, repository):
    trip = snapshot(capacity=4)
    repository.retain_trip(read_model_row(trip))
    boarding(database, trip)
    projector = OccupancyProjector(repository)
    projector.project_batch()
    client = app.test_client()
    history_url = path(trip, staff=True)
    before_response = client.get(history_url, headers=headers)
    assert before_response.status_code == 200, before_response.json
    before = before_response.json
    assert [row["occupancy"] for row in before] == [1]
    assert client.get(path(trip)).json["occupancy"] == 1

    app.config["OCCUPANCY_CLOCK"] = lambda: TERMINAL
    current = client.get(path(trip))
    assert current.json["observed_at"] == utc_instant(TERMINAL)
    assert (current.json["occupancy"], current.json["available_capacity"]) == (0, 4)
    assert client.get(history_url, headers=headers).json == before

    projector.project_terminals(TERMINAL)
    after = client.get(history_url, headers=headers).json
    assert after[:-1] == before
    assert after[-1] == current.json


def test_fr_occ_07_terminal_observation_is_unique(database, repository):
    trip = snapshot(capacity=3)
    trip_id = trip["trip_id"]
    repository.retain_trip(read_model_row(trip))
    boarding(database, trip)
    OccupancyProjector(repository).project_batch()
    gate = Barrier(2, timeout=5)

    def finish(_):
        gate.wait()
        OccupancyProjector(repository).project_terminal(trip_id, TERMINAL)

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(finish, range(2)))
    OccupancyProjector(repository).project_terminals(TERMINAL + timedelta(minutes=1))
    boarding(database, trip)
    OccupancyProjector(repository).project_batch()
    history = repository.history(trip_id, None, None)
    assert [row["occupancy"] for row in history] == [1, 2, 0]
    with database.connect_app() as connection:
        assert connection.execute(
            "SELECT count(*) FROM trip_occupancy_observations WHERE is_terminal"
        ).fetchone() == (1,)


def test_fr_occ_07_terminal_uses_latest_scheduled_snapshot(app, database, repository):
    trip = snapshot()
    trip_id = trip["trip_id"]
    repository.retain_trip(read_model_row(trip))
    boarding(database, trip)
    projector = OccupancyProjector(repository)
    projector.project_batch()
    delayed = TERMINAL + timedelta(minutes=15)
    trip["updated_at"] = utc_instant(START + timedelta(minutes=5))
    trip["stops"][-1]["expected_at"] = utc_instant(delayed)
    repository.retain_trip(read_model_row(trip))

    app.config["OCCUPANCY_CLOCK"] = lambda: TERMINAL
    projector.project_terminals(TERMINAL)
    assert app.test_client().get(path(trip)).json["occupancy"] == 1

    for status in ("cancelled", "withdrawn"):
        trip["status"] = status
        trip["updated_at"] = utc_instant(datetime.fromisoformat(trip["updated_at"])
                                        + timedelta(seconds=1))
        repository.retain_trip(read_model_row(trip))
        projector.project_terminals(delayed)
        assert repository.trip(trip_id)["terminal_at"] is None
        assert len(repository.history(trip_id, None, None)) == 1

    trip["status"] = "scheduled"
    trip["updated_at"] = utc_instant(START + timedelta(minutes=6))
    repository.retain_trip(read_model_row(trip))
    projector.project_terminals(delayed)
    assert [row["occupancy"] for row in repository.history(trip_id, None, None)] == [1, 0]


def test_nfr_dat_01_terminal_migration_preserves_history(database_factory, tmp_path):
    database = database_factory("ticketing", migrate=False)
    for sql in migrations_dir("ticketing").glob("00[1-5]*.sql"):
        shutil.copy(sql, tmp_path)
    before = database.migrate(tmp_path)
    assert before.returncode == 0, before.stderr

    trip = snapshot(capacity=4)
    with database.connect_app() as connection:
        connection.execute(
            "INSERT INTO trip_read_model (trip_id, payload, source_occurred_at) VALUES (%s,%s,%s)",
            (trip["trip_id"], Jsonb(trip), START),
        )
        connection.execute(
            "INSERT INTO trip_occupancy_observations "
            "(trip_id, version, observed_at, occupancy, capacity) VALUES (%s, 1, %s, 2, 4)",
            (trip["trip_id"], START),
        )
    upgrade = database.migrate()
    assert upgrade.returncode == 0, upgrade.stderr
    repository = OccupancyRepository(database.app_url)
    assert repository.trip(trip["trip_id"])["terminal_at"] == TERMINAL
    assert repository.history(trip["trip_id"], None, None) == [
        {"observed_at": START, "occupancy": 2, "capacity": 4}
    ]

    # A previous image still writes snapshots without the terminal_at column.
    delayed = TERMINAL + timedelta(minutes=5)
    trip["stops"][-1]["expected_at"] = utc_instant(delayed)
    with database.connect_app() as connection:
        connection.execute(
            "UPDATE trip_read_model SET payload = %s WHERE trip_id = %s",
            (Jsonb(trip), trip["trip_id"]),
        )
    assert repository.trip(trip["trip_id"])["terminal_at"] == delayed
