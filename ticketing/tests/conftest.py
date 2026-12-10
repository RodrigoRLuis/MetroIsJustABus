from datetime import datetime, timezone
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from ticketing.app import create_app

NOW = 1800000000


@pytest.fixture(scope="module")
def keys():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return key, public


@pytest.fixture
def token(keys, monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(NOW, tz)

    monkeypatch.setattr(jwt.api_jwt, "datetime", FixedClock)
    subject = str(uuid4())

    def sign(**overrides):
        claims = {
            "sub": subject,
            "iss": "core",
            "aud": "metroisjustabus",
            "role": "staff",
            "iat": NOW,
            "exp": NOW + 1800,
            **overrides,
        }
        return jwt.encode(claims, keys[0], algorithm="RS256")

    return sign


@pytest.fixture
def database(database_factory):
    return database_factory("ticketing")


@pytest.fixture
def app_factory(keys):
    pools = []

    def configure(database):
        app = create_app(database_url=database.app_url)
        pool = app.extensions["ticketing.catalogue_pool"]
        pools.append(pool)
        pool.wait()
        app.config.update(
            TESTING=True,
            JWT_PUBLIC_KEY=keys[1],
            OCCUPANCY_CLOCK=lambda: datetime(2026, 12, 8, 12, tzinfo=timezone.utc),
        )
        return app

    yield configure
    for pool in pools:
        pool.close()


@pytest.fixture
def app(database, app_factory):
    return app_factory(database)


@pytest.fixture
def headers(token):
    return {"Authorization": "Bearer " + token(), "Idempotency-Key": "create"}
