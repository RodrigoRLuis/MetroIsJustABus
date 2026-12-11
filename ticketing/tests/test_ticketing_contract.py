from datetime import datetime, timedelta, timezone

from testsupport import contracts
from ticketing.trip_read_model import read_model_row

API = contracts.CONTRACTS / "openapi/ticketing-v1.yaml"
DOC = contracts.load(API)
BASE = "/api/v1/"


def test_nfr_com_03_ticketing_examples():
    for path, _, operation in contracts.operations(DOC):
        if not path.startswith(BASE):
            continue
        for response in operation["responses"].values():
            _, resolved = contracts.response_object(DOC, response)
            media = resolved["content"]["application/json"]
            assert "example" in media or media.get("examples")
    for location, schema, value in contracts.examples(API):
        assert not contracts.errors(schema, value), location


def test_nfr_com_03_ticketing_access():
    for path, _, operation in contracts.operations(DOC):
        if "/admin/" in path:
            role = "staff"
        elif path.removeprefix(BASE).split("/")[0] in {"tickets", "purchases", "validations"}:
            role = "passenger"
        else:
            continue
        assert operation["x-role"] == role
        assert operation["security"] == [{"bearerAuth": []}]
        assert {"401", "403"} <= operation["responses"].keys()


def test_fr_tkt_03_purchase_contract():
    operation = DOC["paths"][BASE + "purchases"]["post"]
    assert set(operation["responses"]) == {"201", "400", "401", "403", "404", "409", "422", "503"}
    _, rejection = contracts.response_object(DOC, operation["responses"]["422"])
    examples = rejection["content"]["application/json"]["examples"]
    assert {item["value"]["error"]["code"] for item in examples.values()} == {
        "PAYMENT_DECLINED",
        "TICKET_TYPE_UNAVAILABLE",
        "PURCHASE_CANCELLED",
    }


def test_fr_tkt_05_purchase_reconciliation_contract():
    responses = DOC["paths"][BASE + "purchases"]["post"]["responses"]
    for status, name, code in (
        ("422", "cancelled", "PURCHASE_CANCELLED"),
        ("503", "dependency_unavailable", "DEPENDENCY_UNAVAILABLE"),
        ("503", "reconciliation_required", "PURCHASE_RECONCILIATION_REQUIRED"),
    ):
        _, response = contracts.response_object(DOC, responses[status])
        value = response["content"]["application/json"]["examples"][name]["value"]
        assert value["error"]["code"] == code


def test_fr_tkt_06_ticket_contract():
    paths = DOC["paths"]
    listing = paths[BASE + "tickets"]["get"]["responses"]
    detail = paths[BASE + "tickets/{ticket_id}"]["get"]["responses"]
    assert set(listing) == {"200", "401", "403", "503"}
    assert set(detail) == {*listing, "404"}
    for responses in (listing, detail):
        _, unavailable = contracts.response_object(DOC, responses["503"])
        assert unavailable["content"]["application/json"]["example"]["error"]["code"] == (
            "DEPENDENCY_UNAVAILABLE"
        )
    schema = contracts.uri(API) + "#/components/schemas/Ticket"
    ticket = detail["200"]["content"]["application/json"]["example"]
    for state in ("issued", "expired", "exhausted"):
        assert not contracts.errors(schema, {**ticket, "state": state})
    assert contracts.errors(schema, {**ticket, "state": "unknown"})


def test_nfr_com_03_ticketing_retry():
    for resource in ("purchases", "validations"):
        operation = DOC["paths"][BASE + resource]["post"]
        parameter = DOC["components"]["parameters"]["IdempotencyKey"]
        assert {"$ref": "#/components/parameters/IdempotencyKey"} in operation["parameters"]
        assert (parameter["in"], parameter["name"], parameter["required"]) == (
            "header",
            "Idempotency-Key",
            True,
        )
        assert "original result" in operation["description"]
        assert "409" in operation["responses"]


def test_fr_val_01_validation_contract():
    operation = DOC["paths"][BASE + "validations"]["post"]
    assert operation["x-role"] == "passenger"
    assert set(operation["responses"]) == {"200", "400", "401", "403", "404", "409", "422", "503"}
    _, rejection = contracts.response_object(DOC, operation["responses"]["422"])
    assert rejection["content"]["application/json"]["example"]["error"]["code"] == (
        "STOP_OUTSIDE_TRIP"
    )


def test_nfr_com_03_validation_examples():
    operation = DOC["paths"][BASE + "validations"]["post"]
    accepted = operation["responses"]["200"]["content"]["application/json"]["example"]
    schema = contracts.uri(API) + "#/components/schemas/Validation"
    rejected = {**accepted, "decision": "rejected", "reason_code": "TICKET_EXPIRED"}
    assert not contracts.errors(schema, accepted)
    assert not contracts.errors(schema, rejected)
    assert contracts.errors(schema, {**accepted, "reason_code": "TICKET_EXPIRED"})
    assert contracts.errors(schema, {**accepted, "decision": "rejected"})


def test_fr_val_09_validation_history_contract():
    operation = DOC["paths"][BASE + "admin/validations"]["get"]
    assert operation["x-role"] == "staff"
    assert operation.get("x-implemented", True) is True
    assert set(operation["responses"]) == {"200", "400", "401", "403", "503"}
    filters = {item["name"]: item for item in operation["parameters"]}
    assert set(filters) == {"ticket_id", "ticket_type_id", "line_id", "trip_id", "stop_id",
                            "from", "until", "limit", "cursor"}
    assert "Inclusive" in filters["from"]["description"]
    assert "Exclusive" in filters["until"]["description"]
    assert filters["limit"]["schema"] == {"type": "integer", "minimum": 1, "maximum": 100,
                                          "default": 50}
    schema = contracts.uri(API) + "#/components/schemas/History"
    empty = {"validations": [], "accepted_count": 0, "rejected_count": 0}
    assert contracts.errors(schema, empty)
    assert not contracts.errors(schema, {**empty, "next_cursor": None})
    assert contracts.errors(schema, {**empty, "next_cursor": ""})


def test_fr_tkt_10_staff_ticket_consultation_contract():
    paths = DOC["paths"]
    listing = paths[BASE + "admin/tickets"]["get"]
    detail = paths[BASE + "admin/tickets/{ticket_id}"]["get"]
    assert listing.get("x-implemented", True) is True
    assert detail.get("x-implemented", True) is True
    assert set(listing["responses"]) == {"200", "400", "401", "403", "503"}
    assert set(detail["responses"]) == {"200", "400", "401", "403", "404", "503"}
    filters = {item["name"]: item["schema"] for item in listing["parameters"]}
    assert set(filters) == {"ticket_type_id", "account_id", "state", "from", "until", "limit",
                            "cursor"}
    assert filters["state"] == {"$ref": "#/components/schemas/Ticket/properties/state"}
    assert filters["limit"] == {"type": "integer", "minimum": 1, "maximum": 100, "default": 50}
    assert "purchased_at descending and ticket_id descending" in listing["description"]
    cursor = next(item for item in listing["parameters"] if item["name"] == "cursor")
    assert "400 INVALID_INPUT" in cursor["description"]
    assert "until at or before from returns 400 INVALID_INPUT" in listing["description"]
    _, invalid_period = contracts.response_object(DOC, listing["responses"]["400"])
    assert invalid_period["content"]["application/json"]["example"]["error"]["code"] == (
        "INVALID_INPUT"
    )
    media = "application/json"
    page = listing["responses"]["200"]["content"][media]["example"]
    ticket = detail["responses"]["200"]["content"][media]["example"]
    assert page == {"items": [ticket], "next_cursor": None}
    assert {"account_id", "purchased_at", "revision", "state"} <= ticket.keys()
    schema = contracts.uri(API) + "#/components/schemas/StaffTicket"
    assert contracts.errors(schema, {**ticket, "state": "unknown"})
    assert contracts.errors(schema, {**ticket, "email": "not-in-the-contract@example.org"})


def test_nfr_dat_03_staff_ticket_purchase_period_examples():
    listing = DOC["paths"][BASE + "admin/tickets"]["get"]
    params = {item["name"]: item for item in listing["parameters"]}
    examples = (params["from"]["examples"], params["until"]["examples"])
    expected = {
        "lisbon_clock_change": (datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc), 60),
        "lisbon_midnight": (datetime(2026, 12, 8, 23, 45, tzinfo=timezone.utc), 30),
    }
    for name, (expected_start, minutes) in expected.items():
        start, end = (datetime.fromisoformat(bound[name]["value"]) for bound in examples)
        assert start == expected_start
        assert end - start == timedelta(minutes=minutes)
    assert "Inclusive" in params["from"]["description"]
    assert "Exclusive" in params["until"]["description"]


def test_fr_tkt_10_staff_catalogue_includes_inactive_types():
    paths = DOC["paths"]
    staff = paths[BASE + "admin/ticket-types"]["get"]
    public = paths[BASE + "ticket-types"]["get"]
    assert staff.get("x-implemented", True) is True
    assert staff["parameters"][0]["name"] == "active"
    assert staff["parameters"][0]["schema"] == {"type": "boolean"}
    assert set(staff["responses"]) == {"200", "400", "401", "403", "500", "503"}
    assert "active and inactive" in staff["description"]
    media = "application/json"
    examples = staff["responses"]["200"]["content"][media]["example"]
    assert {row["active"] for row in examples} == {True, False}
    assert any(row["revision"] is None for row in examples)
    assert public["summary"] == "List available ticket types"
    assert all(row["active"] for row in public["responses"]["200"]["content"][media]["example"])


def test_fr_acc_04_staff_ticket_contract_rejects_passengers():
    paths = DOC["paths"]
    for path in ("admin/ticket-types", "admin/tickets", "admin/tickets/{ticket_id}"):
        operation = paths[BASE + path]["get"]
        assert operation["x-role"] == "staff"
        assert operation["security"] == [{"bearerAuth": []}]
        for status, code in (("401", "AUTHENTICATION_REQUIRED"), ("403", "FORBIDDEN")):
            _, response = contracts.response_object(DOC, operation["responses"][status])
            assert response["content"]["application/json"]["example"]["error"]["code"] == code


def test_nfr_com_03_backfill_failure_contract():
    operation = DOC["paths"][BASE + "validations"]["post"]
    _, response = contracts.response_object(DOC, operation["responses"]["503"])
    example = response["content"]["application/json"]["example"]
    assert example["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "without consuming a journey" in operation["description"]


def test_fr_occ_05_occupancy_contract():
    current = DOC["paths"][BASE + "trips/{trip_id}/occupancy"]["get"]
    history = DOC["paths"][BASE + "admin/trips/{trip_id}/occupancy"]["get"]
    assert "security" not in current
    assert set(current["responses"]) == {"200", "404", "503"}
    assert set(history["responses"]) == {"200", "400", "401", "403", "404", "503"}
    assert history["x-role"] == "staff"
    assert history["description"].find("inclusive from and exclusive until") >= 0
    for operation in (current, history):
        _, response = contracts.response_object(DOC, operation["responses"]["503"])
        example = response["content"]["application/json"]["example"]
        assert example["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    example = current["responses"]["200"]["content"]["application/json"]["example"]
    assert example["available_capacity"] == example["capacity"] - example["occupancy"]


def test_nfr_tst_04_ticketing_trip_contract():
    events = sorted((contracts.CONTRACTS / "events").glob("core.trip.*.schema.json"))
    assert events
    for path in events:
        event = contracts.load(path)["examples"][0]
        assert not contracts.errors(contracts.uri(path), event)
        snapshot = event["data"]
        assert not contracts.validate_response("/api/v1/trips/{trip_id}", "get", 200, snapshot)
        assert read_model_row(snapshot).trip_id == snapshot["trip_id"]


def test_fr_val_03_expired_ticket_returns_a_rejected_decision_with_reason():
    responses = DOC["paths"][BASE + "validations"]["post"]["responses"]
    media = responses["200"]["content"]["application/json"]
    schema = contracts.uri(API) + media["schema"]["$ref"]
    accepted = media["example"]
    expired = {**accepted, "decision": "rejected", "reason_code": "TICKET_EXPIRED"}
    assert not contracts.errors(schema, expired)
    assert not contracts.errors(schema, accepted)
    assert contracts.errors(schema, {**accepted, "decision": "rejected"})
    assert contracts.errors(schema, {**accepted, "reason_code": "TICKET_EXPIRED"})
    assert contracts.errors(schema, {**expired, "reason_code": "ticket expired"})
    _, undecidable = contracts.response_object(DOC, responses["422"])
    assert undecidable["content"]["application/json"]["example"]["error"]["code"] == (
        "STOP_OUTSIDE_TRIP"
    )
