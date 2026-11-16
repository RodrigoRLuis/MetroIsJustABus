"""Shared fixtures. Repository-backed tests run against an in-memory repository everywhere and,
when NOTIFICATION_TEST_DATABASE_URL is set, again against PostgreSQL."""

import copy
import functools
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from notification.app import create_app
from notification.domain import Conflict

JWT_SECRET = "test-secret-that-is-long-enough-for-hs256"
DATABASE_URL = os.getenv("NOTIFICATION_TEST_DATABASE_URL")
TABLES = (
    "notifications",
    "subscriptions",
    "notification_preferences",
    "event_subjects",
    "processed_events",
)


class FakeClock:
    """Time moves only when a test says so."""

    def __init__(self):
        self.current = datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)

    def set(self, instant: datetime) -> None:
        self.current = instant


class InMemoryRepository:
    """Same interface and rules as PostgresRepository, for tests that need no database."""

    def __init__(self):
        self.subscriptions = {}
        self.preferences = {}
        self.notifications = {}
        self.subjects = {}
        self.events = set()

    @contextmanager
    def transaction(self):
        snapshot = copy.deepcopy(self.__dict__)
        try:
            yield self
        except BaseException:
            self.__dict__.update(snapshot)
            raise

    def _target_taken(self, account_id, target_type, target_id, except_id=None):
        return any(
            row["account_id"] == account_id
            and row["target_type"] == target_type
            and row["target_id"] == target_id
            and row["subscription_id"] != except_id
            for row in self.subscriptions.values()
        )

    def add_subscription(self, subscription_id, account_id, target_type, target_id, now):
        if self._target_taken(account_id, target_type, target_id):
            return None
        row = {
            "subscription_id": subscription_id,
            "account_id": account_id,
            "target_type": target_type,
            "target_id": target_id,
            "active": True,
            "created_at": now,
            "updated_at": now,
        }
        self.subscriptions[subscription_id] = row
        return dict(row)

    def list_subscriptions(self, account_id):
        rows = [row for row in self.subscriptions.values() if row["account_id"] == account_id]
        rows.sort(key=lambda row: row["subscription_id"])
        rows.sort(key=lambda row: row["created_at"], reverse=True)
        return [dict(row) for row in rows]

    def update_subscription(self, account_id, subscription_id, changes, now):
        row = self.subscriptions.get(subscription_id)
        if row is None or row["account_id"] != account_id:
            return None
        merged = {**row, **{key: value for key, value in changes.items() if value is not None}}
        if self._target_taken(
            account_id, merged["target_type"], merged["target_id"], except_id=subscription_id
        ):
            raise Conflict()
        merged["updated_at"] = now
        self.subscriptions[subscription_id] = merged
        return dict(merged)

    def delete_subscription(self, account_id, subscription_id):
        row = self.subscriptions.get(subscription_id)
        if row is None or row["account_id"] != account_id:
            return False
        del self.subscriptions[subscription_id]
        return True

    def get_preferences(self, account_id):
        return copy.deepcopy(self.preferences.get(account_id))

    def put_preferences(self, account_id, channels, event_categories, now):
        self.preferences[account_id] = {
            "channels": dict(channels),
            "event_categories": list(event_categories),
        }

    def preferences_for(self, account_ids):
        return {
            account_id: copy.deepcopy(self.preferences[account_id])
            for account_id in account_ids
            if account_id in self.preferences
        }

    def record_event(self, event_id, now):
        if event_id in self.events:
            return False
        self.events.add(event_id)
        return True

    def advance_subject(self, subject_key, occurred_at):
        last = self.subjects.get(subject_key)
        if last is not None and last > occurred_at:
            return False
        self.subjects[subject_key] = occurred_at
        return True

    def matching_accounts(self, refs):
        return sorted(
            {
                row["account_id"]
                for row in self.subscriptions.values()
                if row["active"] and (row["target_type"], row["target_id"]) in refs
            }
        )

    def add_notification(self, notification):
        key = (notification["account_id"], notification["event_id"], notification["channel"])
        if any(
            (row["account_id"], row["event_id"], row["channel"]) == key
            for row in self.notifications.values()
        ):
            return False
        self.notifications[notification["notification_id"]] = {
            **copy.deepcopy(notification),
            "status": "pending",
            "attempts": 0,
            "last_error": None,
            "delivered_at": None,
        }
        return True

    def claim_due(self, now, limit):
        due = [
            row
            for row in self.notifications.values()
            if row["status"] == "pending" and row["next_attempt_at"] <= now
        ]
        due.sort(key=lambda row: (row["next_attempt_at"], row["notification_id"]))
        return [dict(row) for row in due[:limit]]

    def mark_delivered(self, notification_id, attempts, now):
        self.notifications[notification_id].update(
            status="delivered", attempts=attempts, delivered_at=now, last_error=None
        )

    def mark_retry(self, notification_id, attempts, next_attempt_at, error):
        self.notifications[notification_id].update(
            attempts=attempts, next_attempt_at=next_attempt_at, last_error=error
        )

    def mark_failed(self, notification_id, attempts, error):
        self.notifications[notification_id].update(
            status="failed", attempts=attempts, last_error=error
        )

    def list_notifications(self, account_id, limit, offset):
        rows = [row for row in self.notifications.values() if row["account_id"] == account_id]
        rows.sort(key=lambda row: row["notification_id"])
        rows.sort(key=lambda row: row["created_at"], reverse=True)
        return [copy.deepcopy(row) for row in rows[offset : offset + limit]]

    def get_notification(self, account_id, notification_id):
        row = self.notifications.get(notification_id)
        if row is None or row["account_id"] != account_id:
            return None
        return copy.deepcopy(row)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def database_url():
    """A migrated, empty notification database, or a skip when none is configured."""
    if not DATABASE_URL:
        pytest.skip("NOTIFICATION_TEST_DATABASE_URL is not set")
    import psycopg

    from notification.migrate import apply_migrations

    with psycopg.connect(DATABASE_URL) as connection:
        apply_migrations(connection)
        connection.execute(f"TRUNCATE {', '.join(TABLES)}")
    return DATABASE_URL


@pytest.fixture(params=["memory", "postgres"])
def repository_factory(request):
    """A callable returning a context manager that yields a repository, as the app expects."""
    if request.param == "memory":
        repository = InMemoryRepository()

        @contextmanager
        def factory():
            yield repository

        return factory
    from notification.repository import open_repository

    return functools.partial(open_repository, request.getfixturevalue("database_url"))


@pytest.fixture
def client(repository_factory, clock, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", JWT_SECRET)
    return create_app(repository_factory, clock).test_client()


@pytest.fixture
def token():
    def make(account_id=None, role="passenger", secret=JWT_SECRET, expires_in=3600, **claims):
        payload = {
            "sub": account_id or str(uuid.uuid4()),
            "role": role,
            "exp": datetime.now(timezone.utc) + timedelta(seconds=expires_in),
            **claims,
        }
        return jwt.encode(payload, secret, algorithm="HS256")

    return make


@pytest.fixture
def auth(token):
    """Authorization header for a given (or new) passenger account."""

    def make(account_id=None):
        return {"Authorization": f"Bearer {token(account_id)}"}

    return make


@pytest.fixture
def new_id():
    return lambda: str(uuid.uuid4())


@pytest.fixture
def make_event(clock):
    def make(event_type="core.disruption.changed", data=None, occurred_at=None, event_id=None):
        return {
            "event_id": event_id or str(uuid.uuid4()),
            "event_type": event_type,
            "event_version": 1,
            "occurred_at": occurred_at or clock(),
            "producer": "core",
            "correlation_id": str(uuid.uuid4()),
            "data": data or {},
        }

    return make


@pytest.fixture
def serialize():
    """An event as core would publish it."""

    def to_bytes(event):
        wire = {**event, "occurred_at": event["occurred_at"].isoformat()}
        return json.dumps(wire).encode("utf-8")

    return to_bytes


@pytest.fixture
def subscribe(repository_factory, clock, new_id):
    """Store a subscription directly, for tests that are not about the subscription API."""

    def make(account_id, target_type, target_id, active=True):
        with repository_factory() as repository, repository.transaction():
            row = repository.add_subscription(new_id(), account_id, target_type, target_id, clock())
            if not active:
                repository.update_subscription(
                    account_id, row["subscription_id"], {"active": False}, clock()
                )
        return row["subscription_id"]

    return make


@pytest.fixture
def notifications_of(repository_factory):
    def read(account_id):
        with repository_factory() as repository, repository.transaction():
            return repository.list_notifications(account_id, 100, 0)

    return read
