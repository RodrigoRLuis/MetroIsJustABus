import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from threading import Barrier, Thread
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import pytest
from werkzeug.serving import make_server

from platform_common.runtime import ConfigurationError
from ticketing.app import create_app
from ticketing.purchase_repository import PurchaseRepository
from ticketing.purchases import PurchaseService, SimulatedPayment

PATH = "/api/v1/purchases"
ADMIN = "/api/v1/admin/ticket-types"
TERMS = dict(
    name="Day",
    conditions="All lines",
    price={"amount": 315, "currency": "EUR"},
    permitted_journeys=4,
    validity_minutes=1440,
    active=True,
)


@pytest.fixture
def ticket_type(app, headers):
    response = app.test_client().post(ADMIN, headers=headers, json=TERMS)
    assert response.status_code == 201
    return response.json["ticket_type_id"]


@pytest.fixture
def passenger(token):
    account = uuid4()
    return account, {
        "Authorization": "Bearer " + token(role="passenger", sub=str(account)),
        "Idempotency-Key": "purchase",
    }


def buy(app, headers, ident):
    return app.test_client().post(PATH, headers=headers, json={"ticket_type_id": ident})


def test_fr_tkt_04_simulated_payment(monkeypatch):
    for mode, approved in (("approve", True), ("decline", False)):
        monkeypatch.setenv("TICKETING_PAYMENT_MODE", mode)
        assert create_app().config["PAYMENT_SIMULATOR"].approve(160, "EUR") is approved
    monkeypatch.setenv("TICKETING_PAYMENT_MODE", "unknown")
    with pytest.raises(ConfigurationError):
        create_app()


def test_fr_tkt_05_replay_skips_payment():
    repo = Mock(spec=PurchaseRepository)
    payment = Mock(spec=SimulatedPayment)
    account, ident, purchase, ticket = (uuid4() for _ in range(4))
    repo.find_purchase.return_value = {
        "ticket_type_id": ident,
        "purchase_id": purchase,
        "ticket_id": ticket,
        "status": "completed",
    }
    service = PurchaseService(lambda: nullcontext(repo), payment, Mock())
    assert service.buy(account, "same", ident) == {
        "purchase_id": str(purchase),
        "ticket_id": str(ticket),
    }
    payment.approve.assert_not_called()
    repo.record_purchase.assert_not_called()


@pytest.mark.parametrize("status", ["pending", "completed"])
def test_fr_tkt_05_incomplete_purchase_replay_returns_503(keys, passenger, monkeypatch, status):
    account, auth = passenger
    type_id = uuid4()
    repo = Mock(spec=PurchaseRepository)
    repo.find_purchase.return_value = {
        "ticket_type_id": type_id,
        "purchase_id": uuid4(),
        "ticket_id": None,
        "status": status,
    }
    monkeypatch.setattr("ticketing.purchase_api.purchase_transaction", lambda _: nullcontext(repo))
    app = create_app()
    payment = Mock(spec=SimulatedPayment)
    app.config.update(JWT_PUBLIC_KEY=keys[1], PAYMENT_SIMULATOR=payment)

    response = buy(app, auth, str(type_id))

    assert (response.status_code, response.json["error"]["code"]) == (
        503, "DEPENDENCY_UNAVAILABLE",
    )
    repo.find_purchase.assert_called_once_with(account, auth["Idempotency-Key"])
    payment.approve.assert_not_called()
    repo.record_purchase.assert_not_called()
    repo.issue_ticket.assert_not_called()


@pytest.mark.integration
def test_fr_tkt_03_purchase_rejections(app, headers, passenger, ticket_type, database):
    _, auth = passenger
    for credentials, status in [
        ({}, 401),
        ({"Authorization": "Bearer bad"}, 401),
        (headers, 403),
        ({"Authorization": auth["Authorization"]}, 400),
    ]:
        assert buy(app, credentials, ticket_type).status_code == status
    client = app.test_client()
    for data in (
        {},
        {"ticket_type_id": None},
        {"ticket_type_id": "invalid"},
        {"ticket_type_id": ticket_type, "account_id": str(uuid4())},
        {"ticket_type_id": ticket_type, "price": 0},
    ):
        result = client.post(PATH, headers=auth, json=data)
        assert (result.status_code, result.json["error"]["code"]) == (400, "INVALID_INPUT")
    assert buy(app, auth, str(uuid4())).status_code == 404
    assert (
        client.put(
            f"{ADMIN}/{ticket_type}", headers=headers, json={**TERMS, "active": False}
        ).status_code
        == 200
    )
    rejected = buy(app, auth, ticket_type)
    assert (rejected.status_code, rejected.json["error"]["code"]) == (
        422,
        "TICKET_TYPE_UNAVAILABLE",
    )
    with database.connect_app() as conn:
        assert conn.execute("SELECT count(*) FROM purchases").fetchone() == (0,)


@pytest.mark.integration
def test_fr_tkt_03_purchase_terms(app, ticket_type, passenger, database, headers):
    account, auth = passenger
    instant = datetime(2026, 3, 28, 23, 30, tzinfo=timezone.utc)
    app.config["PURCHASE_CLOCK"] = lambda: instant
    revised = {**TERMS, "price": {"amount": 500, "currency": "EUR"}}
    app.test_client().put(f"{ADMIN}/{ticket_type}", headers=headers, json=revised)
    result = buy(app, auth, ticket_type)
    assert result.status_code == 201
    with database.connect_app() as conn:
        row = conn.execute(
            "SELECT p.account_id,t.account_id,r.revision,p.amount,p.currency,p.status,t.state,"
            "t.remaining_journeys,t.valid_from,t.valid_until FROM purchases p"
            " JOIN tickets t USING(purchase_id) JOIN ticket_type_revisions r USING(revision_id)"
            " WHERE p.purchase_id=%s AND t.ticket_id=%s",
            (result.json["purchase_id"], result.json["ticket_id"]),
        ).fetchone()
    assert row == (
        account,
        account,
        2,
        500,
        "EUR",
        "completed",
        "issued",
        4,
        instant,
        instant + timedelta(days=1),
    )


@pytest.mark.integration
def test_fr_tkt_08_ticket_identifiers(app, ticket_type, passenger):
    _, auth = passenger
    identifiers = [
        UUID(buy(app, {**auth, "Idempotency-Key": key}, ticket_type).json["ticket_id"])
        for key in ("one", "two")
    ]
    assert all(ident.version == 4 for ident in identifiers)
    assert len(set(identifiers)) == 2


@pytest.mark.integration
def test_fr_tkt_04_purchase_declined(app, ticket_type, passenger, database):
    _, auth = passenger
    declined = Mock(wraps=SimulatedPayment("decline"))
    app.config["PAYMENT_SIMULATOR"] = declined
    barrier = Barrier(2, timeout=5)

    def submit(_):
        barrier.wait()
        return buy(app, auth, ticket_type)

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(submit, range(2)))
    declined.approve.assert_called_once_with(315, "EUR")
    app.config["PAYMENT_SIMULATOR"] = SimulatedPayment("approve")
    responses.append(buy(app, auth, ticket_type))
    for response in responses:
        assert (response.status_code, response.json["error"]["code"]) == (422, "PAYMENT_DECLINED")
    with database.connect_app() as conn:
        assert conn.execute("SELECT status FROM purchases").fetchall() == [("failed",)]
        assert conn.execute("SELECT count(*) FROM tickets").fetchone() == (0,)


@pytest.mark.integration
def test_fr_tkt_05_purchase_replay(
    app, app_factory, database, headers, passenger, token, ticket_type
):
    _, auth = passenger
    auth = {**auth, "Idempotency-Key": "k" * 4096}
    barrier = Barrier(2, timeout=5)

    def concurrent(_):
        barrier.wait()
        response = buy(app, auth, ticket_type)
        assert response.status_code == 201
        return response.json

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(concurrent, range(2))
    assert first == second
    other = {**auth, "Authorization": "Bearer " + token(role="passenger", sub=str(uuid4()))}
    assert buy(app, other, ticket_type).json["purchase_id"] != first["purchase_id"]
    app.test_client().put(
        f"{ADMIN}/{ticket_type}", headers=headers, json={**TERMS, "active": False}
    )
    restarted = app_factory(database)
    restarted.config["PAYMENT_SIMULATOR"] = SimulatedPayment("decline")
    assert buy(restarted, auth, ticket_type).json == first
    conflict = buy(restarted, auth, str(uuid4()))
    assert (conflict.status_code, conflict.json["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")
    with database.connect_owner() as conn:
        assert conn.execute("SELECT count(*) FROM purchases").fetchone() == (2,)
        assert conn.execute("SELECT count(*) FROM tickets").fetchone() == (2,)
        conn.execute(
            "UPDATE purchases SET idempotency_key='legacy' WHERE purchase_id=%s",
            (first["purchase_id"],),
        )
    assert buy(restarted, {**auth, "Idempotency-Key": "legacy"}, ticket_type).json == first


@pytest.mark.integration
def test_nfr_rel_01_purchase_rollback(app, database, passenger, ticket_type):
    _, auth = passenger
    with database.connect_owner() as conn:
        conn.execute(
            "CREATE FUNCTION interrupt_ticket() RETURNS trigger LANGUAGE plpgsql"
            " AS $$ BEGIN RAISE EXCEPTION 'interrupted' USING ERRCODE='08006'; END $$"
        )
        conn.execute(
            "CREATE TRIGGER interrupt BEFORE INSERT ON tickets"
            " FOR EACH ROW EXECUTE FUNCTION interrupt_ticket()"
        )
    response = buy(app, auth, ticket_type)
    assert (response.status_code, response.json["error"]["code"]) == (503, "DEPENDENCY_UNAVAILABLE")
    with database.connect_owner() as conn:
        assert conn.execute("SELECT count(*) FROM purchases").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM tickets").fetchone() == (0,)
        conn.execute("DROP TRIGGER interrupt ON tickets")
    recovered = buy(app, auth, ticket_type)
    assert recovered.status_code == 201
    assert buy(app, auth, ticket_type).json == recovered.json


@pytest.mark.integration
def test_fr_tkt_04_purchase_http(app, passenger, ticket_type):
    _, auth = passenger
    server = make_server("127.0.0.1", 0, app)
    worker = Thread(target=server.serve_forever)
    worker.start()
    try:
        for mode, expected in (("approve", 201), ("decline", 422)):
            app.config["PAYMENT_SIMULATOR"] = SimulatedPayment(mode)
            request = Request(
                f"http://127.0.0.1:{server.server_port}{PATH}",
                data=json.dumps({"ticket_type_id": ticket_type}).encode(),
                headers={**auth, "Idempotency-Key": mode, "Content-Type": "application/json"},
            )
            try:
                response = urlopen(request, timeout=5)
            except HTTPError as error:
                response = error
            with response:
                assert response.status == expected
                result = json.load(response)
                if expected == 201:
                    assert UUID(result["ticket_id"]).version == 4
                else:
                    assert result["error"]["code"] == "PAYMENT_DECLINED"
    finally:
        server.shutdown()
        worker.join()
        server.server_close()
