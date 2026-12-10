import json
import shutil
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from unittest.mock import Mock
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
import pytest
from werkzeug.serving import make_server

from platform_common.runtime import ConfigurationError
from testsupport import contracts
from testsupport.database import apply_counts, migrations_dir
from ticketing.app import create_app
from ticketing.catalogue import CatalogueService, InvalidInput, KeyConflict, validate_terms
from ticketing.catalogue_repository import CatalogueRepository

PUBLIC = "/api/v1/ticket-types"
ADMIN = "/api/v1/admin/ticket-types"
API = contracts.CONTRACTS / "openapi/ticketing-v1.yaml"
DOC = contracts.load(API)
NOW = 1800000000
TERMS = {
    "name": "Single",
    "price": {"amount": 160, "currency": "EUR"},
    "validity_minutes": 60,
    "permitted_journeys": 1,
    "conditions": "All lines",
    "active": True,
}
LIMIT = 2147483647


def test_fr_tkt_02_public_catalogue_contract():
    for path in (PUBLIC, PUBLIC + "/{ticket_type_id}"):
        operation = DOC["paths"][path]["get"]
        assert not operation.get("security")
        assert {"200", "500", "503"} <= operation["responses"].keys()


@pytest.mark.parametrize("path,method", [(ADMIN, "post"), (ADMIN + "/{ticket_type_id}", "put")])
def test_fr_tkt_01_ticket_type_contract(path, method):
    operation = DOC["paths"][path][method]
    assert {"500", "503"} <= operation["responses"].keys()
    if method == "post":
        assert {"$ref": "#/components/parameters/IdempotencyKey"} in operation["parameters"]
        assert "409" in operation["responses"]
    schema = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    for field in ("price", "validity_minutes", "permitted_journeys"):
        lower = 0 if field == "price" else 1
        for value in (lower - 1, lower, LIMIT, LIMIT + 1):
            entry = {"amount": value, "currency": "EUR"} if field == "price" else value
            assert bool(contracts.errors(contracts.uri(API) + schema, {**TERMS, field: entry})) == (
                value < lower or value > LIMIT
            )
    for field in ("name", "conditions"):
        assert contracts.errors(contracts.uri(API) + schema, {**TERMS, field: "  "})
        assert contracts.errors(contracts.uri(API) + schema, {**TERMS, field: "A\0B"})


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": " "},
        {"conditions": ""},
        {"active": 1},
        {"unknown": 1},
        {"price": None},
        {"price": {"amount": True, "currency": "EUR"}},
        {"price": {"amount": 1, "currency": "eur"}},
        {"validity_minutes": 0},
        {"permitted_journeys": LIMIT + 1},
    ],
)
def test_fr_tkt_01_invalid_configuration(invalid):
    with pytest.raises(InvalidInput):
        validate_terms({**TERMS, **invalid})


def test_nfr_sec_01_staff_access(keys, token):
    app = create_app()
    app.config.update(JWT_PUBLIC_KEY=keys[1])
    client = app.test_client()
    for credentials, status in [
        (None, 401),
        ("bad", 401),
        (token(role="passenger"), 403),
        (token(iss="another"), 401),
        (token(aud="another"), 401),
        (token(iat=NOW - 1800, exp=NOW), 401),
        (token(sub="invalid"), 401),
    ]:
        auth = {"Authorization": "Bearer " + credentials} if credentials else {}
        for verb, path in [(client.post, ADMIN), (client.put, ADMIN + "/" + str(uuid4()))]:
            response = verb(path, json=TERMS, headers=auth)
            assert response.status_code == status
            assert response.json["error"]["code"] == (
                "FORBIDDEN" if status == 403 else "AUTHENTICATION_REQUIRED"
            )


def test_fr_tkt_02_catalogue_missing_database_configuration(keys, headers):
    app = create_app(database_url="")
    app.config["JWT_PUBLIC_KEY"] = keys[1]
    client = app.test_client()
    reads = [(client.get, path, {}) for path in (PUBLIC, f"{PUBLIC}/{uuid4()}", ADMIN)]
    writes = [(client.post, ADMIN, {"json": TERMS}),
              (client.put, f"{ADMIN}/{uuid4()}", {"json": TERMS})]
    for send, path, kwargs in reads + writes:
        response = send(path, headers=headers, **kwargs)
        assert (response.status_code, response.json["error"]["code"]) == (
            500, "CONFIGURATION_ERROR",
        )


def test_nfr_com_05_invalid_catalogue_database_configuration():
    with pytest.raises(ConfigurationError, match="TICKETING_DATABASE_URL"):
        create_app(database_url="invalid-dsn")


def test_fr_acc_04_nfr_sec_01_staff_catalogue_access(keys, token):
    app = create_app()
    app.config.update(JWT_PUBLIC_KEY=keys[1], TICKETING_DATABASE_URL=None)
    client = app.test_client()
    for credentials, status, code in (
        ({}, 401, "AUTHENTICATION_REQUIRED"),
        ({"Authorization": "Bearer invalid"}, 401, "AUTHENTICATION_REQUIRED"),
        ({"Authorization": "Bearer " + token(role="passenger")}, 403, "FORBIDDEN"),
    ):
        response = client.get(ADMIN + "?active=invalid", headers=credentials)
        assert response.status_code == status
        assert response.json["error"]["code"] == code


@pytest.mark.parametrize("query", ["active=", "active=1", "active=true&active=false"])
def test_fr_tkt_10_staff_catalogue_rejects_invalid_filter(keys, headers, query):
    app = create_app()
    app.config.update(JWT_PUBLIC_KEY=keys[1], TICKETING_DATABASE_URL=None)
    response = app.test_client().get(f"{ADMIN}?{query}", headers=headers)
    assert response.status_code == 400
    assert response.json["error"]["code"] == "INVALID_INPUT"


def test_nfr_prf_01_catalogue_times_out_waiting_for_configured_database(keys, headers):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        # The socket accepts TCP connections but never completes a PostgreSQL handshake.
        app = create_app(database_url=f"postgresql://test@127.0.0.1:{port}/test?sslmode=disable")
        app.config["JWT_PUBLIC_KEY"] = keys[1]
        pool = app.extensions["ticketing.catalogue_pool"]
        try:
            assert pool.timeout == 0.05
            for path in (PUBLIC, f"{PUBLIC}/{uuid4()}", ADMIN):
                response = app.test_client().get(path, headers=headers)
                assert (response.status_code, response.json["error"]["code"]) == (
                    503, "DEPENDENCY_UNAVAILABLE",
                )
        finally:
            pool.close()


@pytest.mark.integration
def test_nfr_com_05_staff_catalogue_recovers_from_statement_timeout(app, database, headers):
    client = app.test_client()
    with app.extensions["ticketing.catalogue_pool"].connection() as connection:
        setting = connection.execute("SHOW statement_timeout").fetchone()
        assert setting["statement_timeout"] == "150ms"
    with database.connect_app() as connection:
        connection.execute("LOCK TABLE ticket_types IN ACCESS EXCLUSIVE MODE")
        response = client.get(ADMIN, headers=headers)
        assert (response.status_code, response.json["error"]["code"]) == (
            503, "DEPENDENCY_UNAVAILABLE",
        )
    recovered = client.get(ADMIN, headers=headers)
    assert (recovered.status_code, recovered.json) == (200, [])


@pytest.mark.integration
def test_fr_tkt_01_fr_tkt_02_fr_tkt_10_staff_catalogue(app, database, headers):
    client = app.test_client()
    assert client.get(ADMIN + "?active=false", headers=headers).json == []
    first = client.post(ADMIN, headers=headers, json=TERMS)
    assert first.status_code == 201
    disabled = client.put(
        f"{ADMIN}/{first.json['ticket_type_id']}",
        headers=headers, json={**TERMS, "name": "Updated terms", "active": False},
    )
    assert disabled.status_code == 200
    assert disabled.json["revision"] == 2
    enabled = client.post(
        ADMIN, headers={**headers, "Idempotency-Key": "another-type"}, json=TERMS,
    )
    assert enabled.status_code == 201
    with database.connect_app() as connection:
        unpublished_id = str(connection.execute(
            "INSERT INTO ticket_types (active) VALUES (true) RETURNING ticket_type_id"
        ).fetchone()[0])
    unpublished = {"ticket_type_id": unpublished_id, "active": True, "revision": None}
    response = client.get(ADMIN, headers=headers)
    assert response.status_code == 200
    assert response.json == sorted(
        [disabled.json, enabled.json, unpublished], key=lambda row: row["ticket_type_id"],
    )
    assert not contracts.errors(
        contracts.uri(API) + "#/components/schemas/StaffTicketTypes", response.json,
    )
    assert client.get(ADMIN + "?active=false", headers=headers).json == [disabled.json]
    assert client.get(ADMIN + "?active=true", headers=headers).json == [
        row for row in response.json if row["active"]
    ]
    assert client.get(PUBLIC).json == [enabled.json]
    assert client.get(f"{PUBLIC}/{unpublished_id}").status_code == 404


@pytest.mark.integration
def test_fr_tkt_01_staff_maintains_ticket_type(app, headers):
    client = app.test_client()
    assert (
        client.post(ADMIN, json=TERMS, headers={**headers, "Idempotency-Key": ""}).status_code
        == 400
    )
    assert client.post(ADMIN, json={**TERMS, "name": ""}, headers=headers).status_code == 400
    assert client.put(ADMIN + "/" + str(uuid4()), json=TERMS, headers=headers).status_code == 404
    response = client.post(ADMIN, json=TERMS, headers=headers)
    assert response.status_code == 201
    assert not contracts.errors(
        contracts.uri(API) + "#/components/schemas/TicketType", response.json
    )


@pytest.mark.integration
def test_fr_tkt_01_repeat_put(app, headers):
    client = app.test_client()
    result = client.post(ADMIN, headers=headers, json=TERMS).json
    path = ADMIN + "/" + result["ticket_type_id"]
    update = {**TERMS, "name": "Changed", "active": False}
    first = client.put(path, headers=headers, json=update)
    repeated = client.put(path, headers=headers, json=update)
    assert first.status_code == repeated.status_code == 200
    assert first.json == repeated.json
    assert first.json["revision"] == 2


@pytest.mark.integration
def test_fr_tkt_02_public_catalogue(app, headers):
    client = app.test_client()
    assert client.get(PUBLIC).json == []
    result = client.post(ADMIN, headers=headers, json=TERMS).json
    ident = "/" + result["ticket_type_id"]
    assert client.get(PUBLIC + ident).json == result
    assert client.get(PUBLIC).json == [result]
    client.put(ADMIN + ident, headers=headers, json={**TERMS, "active": False})
    assert client.get(PUBLIC).json == []
    assert client.get(PUBLIC + ident).status_code == 404
    assert client.get(PUBLIC + "/" + str(uuid4())).status_code == 404


@pytest.mark.integration
def test_nfr_com_06_staff_creation_replay(app, database, app_factory, headers, token):
    barrier = threading.Barrier(2, timeout=15)

    def create(_):
        barrier.wait()
        response = app.test_client().post(ADMIN, headers=headers, json=TERMS)
        assert response.status_code == 201
        return response.json

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(create, range(2))
    assert first == second
    client = app_factory(database).test_client()
    client.put(
        ADMIN + "/" + first["ticket_type_id"], headers=headers, json={**TERMS, "name": "New"}
    )
    assert client.post(ADMIN, headers=headers, json=TERMS).json == first
    assert client.post(ADMIN, headers=headers, json={**TERMS, "active": False}).status_code == 409
    assert len(client.get(PUBLIC).json) == 1
    other = {**headers, "Authorization": "Bearer " + token(sub=str(uuid4()))}
    assert (
        client.post(ADMIN, headers=other, json=TERMS).json["ticket_type_id"]
        != first["ticket_type_id"]
    )


@pytest.mark.integration
def test_fr_tkt_01_concurrent_updates(app, headers):
    ident = app.test_client().post(ADMIN, headers=headers, json=TERMS).json["ticket_type_id"]
    barrier = threading.Barrier(2, timeout=15)

    def update(name):
        barrier.wait()
        response = app.test_client().put(
            ADMIN + "/" + ident, headers=headers, json={**TERMS, "name": name}
        )
        assert response.status_code == 200
        return response.json["revision"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(update, ["A", "B"])) == [2, 3]


@pytest.mark.integration
def test_fr_tkt_09_issued_terms_survive_update(app, database, headers):
    client = app.test_client()
    ident = client.post(ADMIN, headers=headers, json=TERMS).json["ticket_type_id"]
    with database.connect_app() as conn:
        purchase, owner = conn.execute(
            "INSERT INTO purchases (account_id,revision_id,amount,currency,idempotency_key,"
            "purchased_at,status) SELECT gen_random_uuid(),revision_id,amount,currency,'buy',"
            "'2026-12-07T10:00:00Z','completed' FROM ticket_type_revisions WHERE ticket_type_id=%s"
            " RETURNING purchase_id,account_id",
            (ident,),
        ).fetchone()
        (ticket,) = conn.execute(
            "INSERT INTO tickets (purchase_id,account_id,state,remaining_journeys,valid_from,"
            "valid_until) VALUES (%s,%s,'issued',1,'2026-12-07','2026-12-08') RETURNING ticket_id",
            (purchase, owner),
        ).fetchone()
    updated = client.put(
        ADMIN + "/" + ident,
        headers=headers,
        json={**TERMS, "price": {"amount": 500, "currency": "EUR"}},
    )
    assert updated.json["price"]["amount"] == 500
    with database.connect_app() as conn:
        assert conn.execute(
            "SELECT r.amount FROM tickets t JOIN purchases p USING (purchase_id)"
            " JOIN ticket_type_revisions r USING (revision_id) WHERE t.ticket_id=%s",
            (ticket,),
        ).fetchone() == (160,)


@pytest.mark.integration
def test_fr_tkt_01_creation_rolls_back(app, database, headers):
    # Fail the second write inside PostgreSQL with a connection-class SQLSTATE.
    with database.connect_owner() as conn:
        conn.execute("""CREATE FUNCTION interrupt_revision() RETURNS trigger LANGUAGE plpgsql
                        AS $$ BEGIN RAISE EXCEPTION 'interrupted' USING ERRCODE='08006'; END $$""")
        conn.execute(
            "CREATE TRIGGER interrupt BEFORE INSERT ON ticket_type_revisions"
            " FOR EACH ROW EXECUTE FUNCTION interrupt_revision()"
        )
    client = app.test_client()
    response = client.post(ADMIN, headers=headers, json=TERMS)
    assert response.status_code == 503
    assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    with database.connect_owner() as conn:
        for table in ("ticket_types", "ticket_type_revisions", "ticket_type_creation_requests"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        conn.execute("DROP TRIGGER interrupt ON ticket_type_revisions")
    assert client.post(ADMIN, headers=headers, json=TERMS).status_code == 201


@pytest.mark.integration
def test_fr_tkt_01_catalogue_workflow(app, headers):
    server = make_server("127.0.0.1", 0, app)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        auth = {**headers, "Content-Type": "application/json"} if data else {}
        with urlopen(Request(base + path, data=data, method=method, headers=auth), timeout=5) as r:
            return r.status, json.load(r)

    try:
        status, created = call("POST", ADMIN, TERMS)
        assert status == 201
        assert call("GET", PUBLIC) == (200, [created])
        path = ADMIN + "/" + created["ticket_type_id"]
        assert call("PUT", path, {**TERMS, "name": "Revised"})[1]["revision"] == 2
        assert call("PUT", path, {**TERMS, "active": False})[1]["active"] is False
        assert call("GET", PUBLIC) == (200, [])
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


@pytest.mark.integration
def test_nfr_com_06_creation_requests_upgrade(database_factory, tmp_path, app_factory, headers):
    db = database_factory("ticketing", migrate=False)
    for path in migrations_dir("ticketing").glob("00[123]*.sql"):
        shutil.copy(path, tmp_path)
    assert db.migrate(tmp_path).returncode == 0
    with db.connect_app() as conn:
        (ident,) = conn.execute(
            "INSERT INTO ticket_types DEFAULT VALUES RETURNING ticket_type_id"
        ).fetchone()
    for _ in range(2):
        result = db.migrate()
        assert result.returncode == 0, result.stderr
    with db.connect_owner() as conn:
        assert apply_counts(conn)["004_ticket_type_creation_requests"] == 1
    with db.connect_app() as conn:
        assert conn.execute(
            "SELECT active FROM ticket_types WHERE ticket_type_id=%s", (ident,)
        ).fetchone() == (True,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM ticket_type_creation_requests")
    client = app_factory(db).test_client()
    for _ in range(2):
        response = client.put(f"{ADMIN}/{ident}", json=TERMS, headers=headers)
        assert response.status_code == 200
        assert response.json == {**TERMS, "ticket_type_id": str(ident), "revision": 1}
    assert client.get(f"{PUBLIC}/{ident}").json == response.json


@pytest.mark.integration
def test_fr_tkt_01_lock_timeout_and_retry(app, database, headers):
    client = app.test_client()
    original = client.post(ADMIN, headers=headers, json=TERMS).json
    ident = original["ticket_type_id"]
    path = f"{ADMIN}/{ident}"
    update = {**TERMS, "name": "Revised"}
    with database.connect_owner() as blocker:
        blocker.execute("SELECT 1 FROM ticket_types WHERE ticket_type_id=%s FOR UPDATE", (ident,))
        response = client.put(path, headers=headers, json=update)
        assert response.status_code == 503
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert client.get(f"{PUBLIC}/{ident}").json == original
    assert client.put(path, headers=headers, json=update).json["revision"] == 2


@pytest.mark.integration
def test_fr_tkt_01_exact_json_input(app, headers):
    client = app.test_client()
    encoded = json.dumps(TERMS)
    content = {"headers": headers, "content_type": "application/json"}
    created = client.post(ADMIN, data=encoded.replace("160", "1.60e2"), **content)
    assert created.status_code == 201
    ident = created.json["ticket_type_id"]
    for body in (
        encoded.replace("160", "160.0000000000000001"),
        json.dumps({**TERMS, "name": "A\0B"}),
        json.dumps({**TERMS, "conditions": "A\0B"}),
    ):
        for response in (
            client.post(ADMIN, data=body, **content),
            client.put(f"{ADMIN}/{ident}", data=body, **content),
        ):
            assert response.status_code == 400
            assert response.json["error"]["code"] == "INVALID_INPUT"
    assert client.get(PUBLIC).json == [{**TERMS, "ticket_type_id": ident, "revision": 1}]


@pytest.mark.integration
def test_fr_tkt_01_http_numeric_boundaries(app, headers):
    client = app.test_client()
    created = client.post(ADMIN, headers=headers, json=TERMS)
    detail = ADMIN + "/" + created.json["ticket_type_id"]
    for field in ("price", "validity_minutes", "permitted_journeys"):
        minimum = 0 if field == "price" else 1
        for number in (minimum - 1, minimum, LIMIT, LIMIT + 1):
            value = {"amount": number, "currency": "EUR"} if field == "price" else number
            body = {**TERMS, field: value}
            key = {**headers, "Idempotency-Key": f"{field}-{number}"}
            good = minimum <= number <= LIMIT
            assert client.post(ADMIN, headers=key, json=body).status_code == (201 if good else 400)
            assert client.put(detail, headers=headers, json=body).status_code == (
                200 if good else 400
            )


def test_fr_tkt_09_service_revisions():
    repo = Mock(spec=CatalogueRepository)
    service = CatalogueService(lambda: nullcontext(repo))
    ident = uuid4()
    repo.lock_type.return_value = {"active": True}
    repo.latest.return_value = {**TERMS, "revision": 3}
    disabled = {**TERMS, "active": False}
    assert service.replace(ident, disabled)["revision"] == 3
    repo.append_revision.assert_not_called()
    repo.set_active.assert_called_once_with(ident, False)
    revised = {**TERMS, "name": "Changed"}
    assert service.replace(ident, revised)["revision"] == 4
    repo.append_revision.assert_called_once_with(ident, 4, revised)


def test_nfr_com_06_service_replays_winning_request():
    repo = Mock(spec=CatalogueRepository)
    staff, winner = uuid4(), uuid4()
    original = {**TERMS, "ticket_type_id": str(winner), "revision": 1}
    record = {"payload": TERMS, "response": original}
    repo.find_request.side_effect = [None, record, record]
    repo.insert_type.return_value = uuid4()
    repo.insert_request.return_value = False
    service = CatalogueService(lambda: nullcontext(repo))
    assert service.create(staff, "key", TERMS) == original
    repo.rollback.assert_called_once_with()
    with pytest.raises(KeyConflict):
        service.create(staff, "key", {**TERMS, "name": "Other"})
    repo.insert_type.assert_called_once_with(True)
