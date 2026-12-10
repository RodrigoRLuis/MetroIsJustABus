import json
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
from threading import Barrier, Thread
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import psycopg
import pytest
from werkzeug.serving import make_server

from platform_common.runtime import ConfigurationError
from ticketing.app import create_app
from ticketing.purchase_repository import PurchaseRepository, purchase_transaction, stored_key
from ticketing.purchases import PurchaseReconciliationService, PurchaseService, SimulatedPayment
from ticketing.reconcile_purchase import main as reconcile_purchase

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


def test_fr_tkt_05_stored_key_format():
    assert stored_key("abc") == (
        "\nsha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_fr_tkt_05_replay_skips_payment():
    repo = Mock(spec=PurchaseRepository)
    payment = Mock(spec=SimulatedPayment)
    account, ident, purchase, ticket = (uuid4() for _ in range(4))
    repo.find_purchase.return_value = {
        "ticket_type_id": ident,
        "purchase_id": purchase,
        "ticket_id": ticket,
        "status": "completed",
        "cancelled": False,
    }
    service = PurchaseService(lambda: nullcontext(repo), payment, Mock())
    assert service.buy(account, "same", ident) == {
        "purchase_id": str(purchase),
        "ticket_id": str(ticket),
    }
    payment.approve.assert_not_called()
    repo.record_purchase.assert_not_called()


@pytest.mark.parametrize(("status", "cancelled", "expected"), [
    ("pending", False, (503, "PURCHASE_RECONCILIATION_REQUIRED")),
    ("completed", False, (503, "PURCHASE_RECONCILIATION_REQUIRED")),
    ("pending", True, (422, "PURCHASE_CANCELLED")),
])
def test_fr_tkt_05_incomplete_purchase_replays_recorded_outcome(
    app_factory, passenger, monkeypatch, status, cancelled, expected,
):
    account, auth = passenger
    type_id = uuid4()
    repo = Mock(spec=PurchaseRepository)
    repo.find_purchase.return_value = {
        "ticket_type_id": type_id,
        "purchase_id": uuid4(),
        "ticket_id": None,
        "status": status,
        "cancelled": cancelled,
    }
    monkeypatch.setattr("ticketing.purchase_api.purchase_transaction", lambda _: nullcontext(repo))
    app = app_factory()
    payment = Mock(spec=SimulatedPayment)
    app.config["PAYMENT_SIMULATOR"] = payment

    response = buy(app, auth, str(type_id))

    assert (response.status_code, response.json["error"]["code"]) == expected
    repo.find_purchase.assert_called_once_with(account, auth["Idempotency-Key"])
    payment.approve.assert_not_called()
    repo.record_purchase.assert_not_called()
    repo.issue_ticket.assert_not_called()


@pytest.mark.parametrize(("status", "has_ticket", "confirmed", "eligible"), [
    (None, False, True, False),
    ("failed", False, True, False),
    ("pending", False, False, False),
    ("completed", True, True, False),
    ("pending", False, True, True),
    ("completed", False, True, True),
])
def test_fr_tkt_05_reconciliation_checks_eligibility(status, has_ticket, confirmed, eligible):
    account, purchase_id = uuid4(), uuid4()
    repo = Mock(spec=PurchaseRepository)
    repo.lock_purchase.return_value = None if status is None else {"status": status}
    repo.has_ticket.return_value = has_ticket
    repo.record_cancellation.return_value = True
    service = PurchaseReconciliationService(lambda: nullcontext(repo))

    assert service.cancel_incomplete(
        account, purchase_id, "SUP-170", confirm_no_charge=confirmed,
    ) is eligible
    if confirmed:
        repo.lock_purchase.assert_called_once_with(account, purchase_id)
    else:
        repo.lock_purchase.assert_not_called()
    if eligible:
        repo.record_cancellation.assert_called_once_with(purchase_id, "SUP-170")
    else:
        repo.record_cancellation.assert_not_called()


def test_fr_tkt_05_reconciliation_has_no_http_route(app_factory):
    write_routes = {
        (method, rule.rule)
        for rule in app_factory().url_map.iter_rules()
        for method in rule.methods - {"GET", "HEAD", "OPTIONS"}
    }
    assert write_routes == {
        ("POST", PATH),
        ("POST", ADMIN),
        ("PUT", f"{ADMIN}/<type_id>"),
        ("POST", "/api/v1/validations"),
    }


def test_nfr_rel_01_reconciliation_command_reports_database_unavailable(monkeypatch, capsys):
    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        port = endpoint.getsockname()[1]
        url = f"postgresql://test@127.0.0.1:{port}/test?sslmode=disable"
        monkeypatch.setenv("TICKETING_MIGRATION_DATABASE_URL", url)
        assert reconcile_purchase([
            "cancel", str(uuid4()), str(uuid4()), "--reference", "SUP-170", "--confirm-no-charge",
        ]) == 1
    captured = capsys.readouterr()
    assert "Verify the database and retry" in captured.err
    assert url not in captured.err


def seed_incomplete_purchase(database, account, ticket_type, key, status):
    purchased_at = datetime(2026, 12, 10, tzinfo=timezone.utc)
    with database.connect_owner() as conn:
        return conn.execute(
            "INSERT INTO purchases (revision_id, account_id, amount, currency, idempotency_key,"
            " purchased_at, status) SELECT revision_id, %s, amount, currency, %s, %s, %s"
            " FROM ticket_type_revisions WHERE ticket_type_id=%s RETURNING purchase_id",
            (account, stored_key(key), purchased_at, status, ticket_type),
        ).fetchone()[0]


@pytest.mark.integration
@pytest.mark.parametrize("status", ["pending", "completed"])
def test_fr_tkt_05_reconcile_incomplete_purchase(
    app, app_factory, database, passenger, token, ticket_type, monkeypatch, capsys, status,
):
    account, auth = passenger
    key = auth["Idempotency-Key"]
    purchase_id = seed_incomplete_purchase(database, account, ticket_type, key, status)
    monkeypatch.setenv("TICKETING_MIGRATION_DATABASE_URL", database.migration_url)
    payment = Mock(spec=SimulatedPayment)
    app.config["PAYMENT_SIMULATOR"] = payment
    first = buy(app, auth, ticket_type)
    assert (first.status_code, first.json["error"]["code"]) == (
        503, "PURCHASE_RECONCILIATION_REQUIRED",
    )
    assert reconcile_purchase(["list", str(account)]) == 0
    assert str(purchase_id) in capsys.readouterr().out
    command = ["cancel", str(account), str(purchase_id), "--reference", "SUP-170"]
    with pytest.raises(SystemExit) as missing_confirmation:
        reconcile_purchase(command)
    assert missing_confirmation.value.code == 2
    command.append("--confirm-no-charge")
    assert reconcile_purchase([command[0], str(uuid4()), *command[2:]]) == 1
    with database.connect_app() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO purchase_cancellations (purchase_id, reference) VALUES (%s, 'app')",
            (purchase_id,),
        )
    @contextmanager
    def interrupted_transaction():
        with purchase_transaction(database.owner_url) as repo:
            yield repo
            raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        PurchaseReconciliationService(interrupted_transaction).cancel_incomplete(
            account, purchase_id, "rolled-back", confirm_no_charge=True,
        )
    assert buy(app, auth, ticket_type).json["error"]["code"] == "PURCHASE_RECONCILIATION_REQUIRED"

    barrier = Barrier(2, timeout=5)

    def cancel(_):
        barrier.wait()
        return reconcile_purchase(command)

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(cancel, range(2))) == [0, 1]
    assert reconcile_purchase([*command[:4], "replacement", *command[5:]]) == 1
    capsys.readouterr()
    assert reconcile_purchase(["list", str(account)]) == 0
    assert capsys.readouterr().out == ""
    payment.approve.assert_not_called()
    restarted = app_factory(database)
    restarted.config["PAYMENT_SIMULATOR"] = payment
    replay = buy(restarted, auth, ticket_type)
    assert (replay.status_code, replay.json["error"]["code"]) == (422, "PURCHASE_CANCELLED")
    conflict = buy(restarted, auth, str(uuid4()))
    assert (conflict.status_code, conflict.json["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")
    payment.approve.assert_not_called()
    other_auth = {**auth, "Authorization": "Bearer " + token(role="passenger", sub=str(uuid4()))}
    other = buy(app_factory(database), other_auth, ticket_type)
    assert other.status_code == 201
    assert other.json["purchase_id"] != str(purchase_id)
    with database.connect_owner() as conn:
        cancellation = conn.execute("SELECT reference FROM purchase_cancellations").fetchall()
        purchase = conn.execute(
            "SELECT status FROM purchases WHERE purchase_id=%s", (purchase_id,)
        ).fetchone()
        ticket = conn.execute(
            "SELECT ticket_id FROM tickets WHERE purchase_id=%s", (purchase_id,)
        ).fetchone()
        assert cancellation == [("SUP-170",)]
        assert purchase == (status,)
        assert ticket is None
    rollback = database.rollback(revision="007_purchase_cancellations")
    assert rollback.returncode != 0
    assert "Cannot remove recorded purchase cancellations" in rollback.stderr
    assert buy(restarted, auth, ticket_type).json["error"]["code"] == "PURCHASE_CANCELLED"


@pytest.mark.integration
def test_fr_tkt_05_refuse_cancellation_of_definitive_purchase(
    app, database, passenger, ticket_type,
):
    account, auth = passenger
    response = buy(app, auth, ticket_type)
    assert response.status_code == 201
    issued_purchase = UUID(response.json["purchase_id"])
    declined_purchase = seed_incomplete_purchase(database, account, ticket_type, "other", "failed")
    service = PurchaseReconciliationService(lambda: purchase_transaction(database.owner_url))
    assert service.list_incomplete(account) == []
    assert not service.cancel_incomplete(account, issued_purchase, "issued", confirm_no_charge=True)
    assert not service.cancel_incomplete(
        account, declined_purchase, "declined", confirm_no_charge=True,
    )
    with database.connect_owner() as conn:
        assert conn.execute("SELECT count(*) FROM purchase_cancellations").fetchone() == (0,)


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
