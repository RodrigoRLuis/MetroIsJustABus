import threading

import psycopg

from notification.migrate import MIGRATIONS_DIR, apply_migrations


def test_nfr_dep_08_migrations_apply_once_and_are_recorded(database_url):
    versions = sorted(path.stem for path in MIGRATIONS_DIR.glob("*.sql"))
    assert versions[:2] == ["001_foundation", "002_notification_service"]

    with psycopg.connect(database_url) as connection:
        # The fixture already migrated: a second run finds nothing to do.
        assert apply_migrations(connection) == []
        recorded = [
            row[0]
            for row in connection.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        assert recorded == versions
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )
        }
        assert {
            "processed_events",
            "subscriptions",
            "notification_preferences",
            "notifications",
            "event_subjects",
            "schema_migrations",
        } <= tables


def test_nfr_dep_08_services_starting_together_do_not_migrate_twice(database_url):
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "DROP TABLE IF EXISTS schema_migrations, notifications, subscriptions, "
            "notification_preferences, event_subjects, processed_events"
        )
    start = threading.Barrier(2)
    applied, errors = [], []

    def migrate():
        try:
            with psycopg.connect(database_url) as connection:
                start.wait(timeout=10)
                applied.append(apply_migrations(connection))
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=migrate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    # One caller applied everything, the other waited for the lock and found nothing left.
    assert sorted(applied, key=len) == [[], ["001_foundation", "002_notification_service"]]


def test_nfr_dep_08_failed_migration_leaves_no_trace(database_url, tmp_path):
    (tmp_path / "900_ok.sql").write_text("CREATE TABLE migration_probe (id INT);")
    (tmp_path / "901_broken.sql").write_text("CREATE TABLE migration_probe (id INT);")
    with psycopg.connect(database_url) as connection:
        try:
            apply_migrations(connection, tmp_path)
            raise AssertionError("the broken migration should have failed")
        except psycopg.Error:
            pass
        assert connection.execute("SELECT to_regclass('migration_probe')").fetchone()[0] is None
        recorded = connection.execute(
            "SELECT count(*) FROM schema_migrations WHERE version LIKE '90%'"
        ).fetchone()[0]
        assert recorded == 0
