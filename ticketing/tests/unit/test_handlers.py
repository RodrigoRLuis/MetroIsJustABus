from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from ticketing.app import create_app
from ticketing.domain.ticket_types import (
    DatabaseUnavailable,
    NameConflict,
    NotFound,
    VersionConflict,
)
from ticketing.handlers.ticket_types import admin_blueprint
from ticketing.services.ticket_types import TicketTypeService
from ticketing.tests.contract.test_ticket_types import DOCUMENT, assert_response


@pytest.fixture
def http_app(instant):
    repository = Mock()
    service = TicketTypeService(repository, clock=lambda: instant)
    app = create_app(repository, clock=lambda: instant)
    app.testing = True

    def verified_test_principal(authorization):
        # This fixture tests the handler boundary, not JWT cryptographic validity.
        if authorization == "test-only-staff":
            return SimpleNamespace(role="staff", scope="verified-test-staff")
        if authorization == "test-only-passenger":
            return SimpleNamespace(role="passenger", scope="verified-test-passenger")
        return None

    app.register_blueprint(admin_blueprint(lambda: service, verified_test_principal))
    return app, repository


def headers(**extra):
    return {"Authorization": "test-only-staff", "Idempotency-Key": "test-key", **extra}


def test_fr_tkt_01_http_create_replace_admin_reads(http_app, definition_payload):
    app, repository = http_app
    example = DOCUMENT["components"]["schemas"]["TicketType"]["example"]
    repository.create.return_value = (example, "/api/v1/admin/ticket-types/" + example["id"])
    repository.get.return_value = example
    repository.replace.return_value = {**example, "version": 2}
    client = app.test_client()
    response = client.post("/api/v1/admin/ticket-types", json=definition_payload, headers=headers())
    assert response.status_code == 201
    assert_response("/api/v1/admin/ticket-types", "post", response)
    response = client.get(response.headers["Location"], headers=headers())
    assert_response("/api/v1/admin/ticket-types/{ticket_type_id}", "get", response)
    response = client.put(
        "/api/v1/admin/ticket-types/" + example["id"],
        json={**definition_payload, "expected_version": 1},
        headers=headers(),
    )
    assert response.json["version"] == 2
    assert_response("/api/v1/admin/ticket-types/{ticket_type_id}", "put", response)


def test_fr_tkt_02_http_public_list_detail_pagination(http_app):
    app, repository = http_app
    example = DOCUMENT["components"]["schemas"]["TicketType"]["example"]
    repository.list.return_value = {"items": [example], "limit": 1, "offset": 0, "total": 1}
    repository.get.return_value = example
    response = app.test_client().get("/api/v1/ticket-types?limit=1&offset=0")
    assert_response("/api/v1/ticket-types", "get", response)
    repository.list.assert_called_once_with(1, 0, public=True, is_active=None)
    response = app.test_client().get("/api/v1/ticket-types/" + example["id"])
    assert_response("/api/v1/ticket-types/{ticket_type_id}", "get", response)


def test_fr_tkt_02_empty_inactive_and_missing(http_app):
    app, repository = http_app
    repository.list.return_value = {"items": [], "limit": 20, "offset": 0, "total": 0}
    repository.get.side_effect = NotFound()
    assert app.test_client().get("/api/v1/ticket-types").json["items"] == []
    response = app.test_client().get("/api/v1/ticket-types/" + str(uuid4()))
    assert response.status_code == 404
    assert_response("/api/v1/ticket-types/{ticket_type_id}", "get", response)


@pytest.mark.parametrize(
    "path",
    [
        "?is_active=false",
        "?limit=0",
        "?limit=101",
        "?offset=-1",
        "?offset=1.0",
        "?limit=true",
        "?limit=1&limit=2",
        "?unknown=x",
        "?offset=" + "1" * 5000,
    ],
)
def test_fr_tkt_02_public_filter_cannot_expose_inactive(http_app, path):
    app, repository = http_app
    response = app.test_client().get("/api/v1/ticket-types" + path)
    assert response.status_code == 400
    assert_response("/api/v1/ticket-types", "get", response)
    repository.list.assert_not_called()


@pytest.mark.parametrize(
    "input_value", [None, [], {}, {"unknown": 1}, {"permitted_journeys": True}]
)
def test_fr_tkt_01_invalid_structure_returns_400(http_app, input_value):
    app, repository = http_app
    response = app.test_client().post(
        "/api/v1/admin/ticket-types", json=input_value, headers=headers()
    )
    assert response.status_code == 400
    assert response.json["error"]["code"] == "INVALID_REQUEST"
    repository.create.assert_not_called()


@pytest.mark.parametrize(
    "body,content_type",
    [("not-json", "application/json"), ("{}", "text/plain"), ("x" * 65537, "application/json")],
    ids=["malformed-json", "wrong-content-type", "oversized-body"],
)
def test_fr_tkt_01_invalid_content_returns_400(http_app, body, content_type):
    app, repository = http_app
    response = app.test_client().post(
        "/api/v1/admin/ticket-types", data=body, content_type=content_type, headers=headers()
    )
    assert response.status_code == 400
    assert response.json["error"]["code"] == "INVALID_REQUEST"
    repository.create.assert_not_called()


def test_fr_tkt_01_invalid_domain_returns_422(http_app, definition_payload):
    app, repository = http_app
    response = app.test_client().post(
        "/api/v1/admin/ticket-types",
        json={**definition_payload, "permitted_journeys": 0},
        headers=headers(),
    )
    assert response.status_code == 422
    assert response.json["error"]["code"] == "INVALID_TICKET_TYPE"
    repository.create.assert_not_called()


@pytest.mark.parametrize(
    "exception,status",
    [
        (NameConflict(), 409),
        (VersionConflict(), 409),
        (NotFound(), 404),
        (DatabaseUnavailable(), 503),
    ],
)
def test_fr_tkt_01_mutation_error_responses(http_app, definition_payload, exception, status):
    app, repository = http_app
    repository.replace.side_effect = exception
    response = app.test_client().put(
        "/api/v1/admin/ticket-types/" + str(uuid4()),
        json={**definition_payload, "expected_version": 1},
        headers=headers(),
    )
    assert response.status_code == status
    assert response.json["error"]["code"] == exception.code
    assert_response("/api/v1/admin/ticket-types/{ticket_type_id}", "put", response)


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/admin/ticket-types"),
        ("post", "/api/v1/admin/ticket-types"),
        ("get", "/api/v1/admin/ticket-types/" + str(uuid4())),
        ("put", "/api/v1/admin/ticket-types/" + str(uuid4())),
    ],
)
@pytest.mark.parametrize("authorization,status", [(None, 401), ("test-only-passenger", 403)])
def test_fr_acc_04_handler_guard_runs_before_business_logic(
    http_app, method, path, authorization, status
):
    app, repository = http_app
    response = app.test_client().open(
        path,
        method=method,
        headers={} if authorization is None else {"Authorization": authorization},
        data="malformed",
        content_type="application/json",
    )
    assert response.status_code == status
    assert repository.method_calls == []
    if status == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("correlation", ["request-correlation", None])
def test_nfr_obs_03_ticket_type_error_correlation(http_app, correlation):
    app, _ = http_app
    response = app.test_client().get(
        "/api/v1/ticket-types/invalid-uuid",
        headers={} if correlation is None else {"X-Correlation-Id": correlation},
    )
    assert response.status_code == 400
    value = response.json["error"]["correlation_id"]
    assert value and value == response.headers["X-Correlation-Id"]
    if correlation:
        assert value == correlation


def test_fr_tkt_02_database_down_returns_503(http_app):
    app, repository = http_app
    repository.list.side_effect = DatabaseUnavailable()
    response = app.test_client().get("/api/v1/ticket-types")
    assert response.status_code == 503
    assert_response("/api/v1/ticket-types", "get", response)


def test_fr_acc_04_no_production_test_verifier():
    app = create_app(Mock())
    assert all("/admin/" not in str(rule) for rule in app.url_map.iter_rules())
    with pytest.raises(TypeError):
        admin_blueprint(lambda: Mock(), None)


def test_fr_tkt_09_no_historical_edit_or_delete_api(http_app):
    app, _ = http_app
    assert (
        app.test_client()
        .delete("/api/v1/admin/ticket-types/" + str(uuid4()), headers=headers())
        .status_code
        == 405
    )
    assert (
        app.test_client().get("/api/v1/ticket-types/" + str(uuid4()) + "/revisions").status_code
        == 404
    )


def test_nfr_tst_04_all_ticket_type_operations_conform(http_app, definition_payload):
    app, repository = http_app
    example = deepcopy(DOCUMENT["components"]["schemas"]["TicketType"]["example"])
    page = {"items": [example], "limit": 20, "offset": 0, "total": 1}
    repository.list.return_value = page
    repository.get.return_value = example
    repository.replace.return_value = example
    repository.create.return_value = (example, "/api/v1/admin/ticket-types/" + example["id"])
    paths = DOCUMENT["paths"]
    for path, methods in paths.items():
        if not path.startswith("/api/v1/"):
            continue
        for method in ("get", "post", "put"):
            if method not in methods:
                continue
            payload = (
                {**definition_payload, "expected_version": 1}
                if method == "put"
                else (definition_payload if method == "post" else None)
            )
            response = app.test_client().open(
                path.replace("{ticket_type_id}", example["id"]),
                method=method,
                json=payload,
                headers=headers(),
            )
            assert_response(path, method, response)
