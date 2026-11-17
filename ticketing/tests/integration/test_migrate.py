from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from ticketing.migrate import MIGRATIONS, migrate

pytestmark = pytest.mark.integration


def test_nfr_dep_08_fresh_install(database_url):
    assert migrate(database_url) == 2
    with psycopg.connect(database_url) as connection:
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2


def test_nfr_dep_08_upgrade_preserves_foundation_rows(database_url):
    event_id, trip_id = uuid4(), uuid4()
    with psycopg.connect(database_url) as connection:
        connection.execute((MIGRATIONS / "001_foundation.sql").read_text())
        connection.execute("INSERT INTO processed_events(event_id) VALUES (%s)", (event_id,))
        connection.execute("INSERT INTO trip_read_model VALUES (%s,'{}',NOW())", (trip_id,))
    migrate(database_url)
    with psycopg.connect(database_url) as connection:
        assert connection.execute("SELECT event_id FROM processed_events").fetchone()[0] == event_id
        assert connection.execute("SELECT trip_id FROM trip_read_model").fetchone()[0] == trip_id


def test_nfr_dep_08_rerun_is_noop(database_url):
    migrate(database_url)
    assert migrate(database_url) == 0


def test_nfr_dep_08_concurrent_runners(database_url):
    barrier = Barrier(2)

    def run(_):
        barrier.wait(timeout=5)
        return migrate(database_url)

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(run, range(2))) == [0, 2]


def test_nfr_dep_08_failed_migration_rolls_back(database_url, tmp_path):
    migrate(database_url)
    for path in MIGRATIONS.glob("*.sql"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    failed = tmp_path / "003_failed.sql"
    failed.write_text("CREATE TABLE never_committed(id INT); SELECT invalid_column;")
    with pytest.raises(psycopg.errors.UndefinedColumn):
        migrate(database_url, tmp_path)
    with psycopg.connect(database_url) as connection:
        assert connection.execute("SELECT to_regclass('never_committed')").fetchone()[0] is None
        assert connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 2
    failed.write_text("CREATE TABLE now_committed(id INT);")
    assert migrate(database_url, tmp_path) == 1


def test_nfr_dep_08_checksum_drift_blocks_startup(database_url, tmp_path):
    migrate(database_url)
    for path in MIGRATIONS.glob("*.sql"):
        (tmp_path / path.name).write_bytes(path.read_bytes() + b"\n-- drift\n")
    with pytest.raises(ValueError, match="checksum drift"):
        migrate(database_url, tmp_path)


def test_nfr_dep_08_missing_or_duplicate_versions_rejected(database_url, tmp_path):
    with pytest.raises(ValueError):
        migrate(database_url, tmp_path)
    (tmp_path / "001_a.sql").write_text("SELECT 1;")
    (tmp_path / "001_b.sql").write_text("SELECT 1;")
    with pytest.raises(ValueError):
        migrate(database_url, tmp_path)
