import pytest

from platform_common.runtime import ConfigurationError
from ticketing.app import create_app


@pytest.mark.parametrize("value", [None, "not-a-public-key"])
def test_nfr_sec_01_missing_or_malformed_key_stops_ticketing(monkeypatch, value):
    monkeypatch.delenv("JWT_PUBLIC_KEY", raising=False)
    if value is not None:
        monkeypatch.setenv("JWT_PUBLIC_KEY", value)

    with pytest.raises(ConfigurationError, match="JWT_PUBLIC_KEY"):
        create_app()


@pytest.mark.parametrize(("path", "role"), [
    ("/api/v1/admin/ticket-types", "staff"),
    ("/api/v1/purchases", "passenger"),
])
def test_nfr_sec_01_writes_reject_tokens_at_expiry(app_factory, token, auth_clock, path, role):
    client = app_factory().test_client()
    headers = {"Authorization": "Bearer " + token(role=role), "Idempotency-Key": "test"}

    auth_clock.advance(1799)
    assert client.post(path, headers=headers, json={}).status_code == 400
    auth_clock.advance(1)
    response = client.post(path, headers=headers, json={})
    assert (response.status_code, response.json["error"]["code"]) == (
        401, "AUTHENTICATION_REQUIRED",
    )
    assert response.headers["WWW-Authenticate"] == "Bearer"
