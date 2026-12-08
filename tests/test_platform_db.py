"""Database connections of the backends have timeouts and map failures to DependencyUnavailable
(NFR-COM-05; TD-009 of add-subscriptions-and-preferences)."""

import psycopg
import pytest

from platform_common import db

# Nothing listens on port 1, so every connection attempt is refused at once.
UNREACHABLE = "postgresql://notification_app:secret-password@127.0.0.1:1/notification_db"


def test_nfr_com_05_connection_has_connect_and_statement_timeouts(monkeypatch):
    captured = {}

    def refuse(url, **kwargs):
        captured.update(kwargs)
        raise psycopg.OperationalError("refused")

    monkeypatch.setattr(db.psycopg, "connect", refuse)
    with pytest.raises(db.DependencyUnavailable):
        with db.connect("postgresql://unused", "notification"):
            pass

    assert captured["connect_timeout"] == db.CONNECT_TIMEOUT_SECONDS
    assert f"statement_timeout={db.STATEMENT_TIMEOUT_MS}" in captured["options"]
    assert db.STATEMENT_TIMEOUT_MS < 200  # consultation budget per attempt


def test_nfr_com_05_unreachable_database_raises_dependency_unavailable():
    with pytest.raises(db.DependencyUnavailable) as raised:
        with db.connect(UNREACHABLE, "notification"):
            pass

    assert str(raised.value) == "The notification database is unavailable."
    assert "secret-password" not in str(raised.value)
