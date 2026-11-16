"""Contract tests: the OpenAPI document and the consumed-event schema against the code."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from notification.app import create_app
from notification.channels import default_channels
from notification.domain import InvalidEvent, parse_event
from notification.services import DeliveryService, EventProcessor

CONTRACTS = Path(__file__).parents[2] / "contracts"
LINE = "11111111-1111-4111-8111-111111111111"
METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture(scope="module")
def openapi():
    return yaml.safe_load((CONTRACTS / "openapi" / "notification-v1.yaml").read_text("utf-8"))


@pytest.fixture(scope="module")
def event_schema():
    path = CONTRACTS / "events" / "notification-consumed-event-v1.schema.json"
    return json.loads(path.read_text("utf-8"))


def _json_schema(node):
    """OpenAPI 3.0 writes nullability as `nullable: true`; JSON Schema as a type list."""
    if isinstance(node, list):
        return [_json_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    converted = {key: _json_schema(value) for key, value in node.items() if key != "nullable"}
    if node.get("nullable") and "type" in converted:
        converted["type"] = [converted["type"], "null"]
    return converted


def assert_matches(openapi, schema_name, body):
    schema = {
        "$ref": f"#/components/schemas/{schema_name}",
        "components": _json_schema(copy.deepcopy(openapi["components"])),
    }
    jsonschema.validate(body, schema, format_checker=jsonschema.FormatChecker())


def test_notification_openapi_document_is_well_formed(openapi):
    assert openapi["openapi"].startswith("3.0")
    assert openapi["info"]["version"]
    schemas = openapi["components"]["schemas"]
    for name, schema in schemas.items():
        jsonschema.Draft202012Validator.check_schema(_json_schema(schema))
    # Every $ref in the document points at something that exists.
    for ref in _refs(openapi):
        node = openapi
        for part in ref.removeprefix("#/").split("/"):
            node = node[part]
    for path, item in openapi["paths"].items():
        if not path.startswith("/api/v1/"):
            continue
        for method in METHODS & set(item):
            operation = item[method]
            assert operation["security"] == [{"bearerAuth": []}], (method, path)
            assert {"401", "403", "503"} <= set(operation["responses"]), (method, path)


def _refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref":
                yield value
            else:
                yield from _refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _refs(item)


def test_notification_api_matches_openapi_contract(
    openapi, client, auth, new_id, repository_factory, clock, make_event
):
    # The same operations are documented and implemented.
    documented = {
        (method.upper(), path)
        for path, item in openapi["paths"].items()
        for method in METHODS & set(item)
    }
    implemented = {
        (method, str(rule).replace("<", "{").replace(">", "}"))
        for rule in create_app().url_map.iter_rules()
        for method in rule.methods - {"HEAD", "OPTIONS"}
        if rule.endpoint != "static"
    }
    assert implemented == documented

    # And the bodies they return have the documented shape.
    account = new_id()
    headers = auth(account)
    created = client.post(
        "/api/v1/subscriptions", json={"target_type": "line", "target_id": LINE}, headers=headers
    )
    assert_matches(openapi, "Subscription", created.json)
    listed = client.get("/api/v1/subscriptions", headers=headers).json
    for row in listed["subscriptions"]:
        assert_matches(openapi, "Subscription", row)
    patched = client.patch(
        f"/api/v1/subscriptions/{created.json['subscription_id']}",
        json={"active": True},
        headers=headers,
    )
    assert_matches(openapi, "Subscription", patched.json)

    assert_matches(
        openapi, "Preferences", client.get("/api/v1/notification-preferences", headers=headers).json
    )
    stored = client.put(
        "/api/v1/notification-preferences",
        json={"channels": {"in_app": True}, "event_categories": ["disruption"]},
        headers=headers,
    )
    assert_matches(openapi, "Preferences", stored.json)

    with repository_factory() as repository:
        processor = EventProcessor(repository, clock)
        processor.process(make_event("core.trip.cancelled", {"trip_id": new_id(), "line_id": LINE}))
        DeliveryService(repository, default_channels(), clock).deliver_due()
        processor.process(make_event("core.trip.cancelled", {"trip_id": new_id(), "line_id": LINE}))
    history = client.get("/api/v1/notifications", headers=headers).json
    assert {row["status"] for row in history["notifications"]} == {"pending", "delivered"}
    for row in history["notifications"]:
        assert_matches(openapi, "Notification", row)
        one = client.get(f"/api/v1/notifications/{row['notification_id']}", headers=headers)
        assert_matches(openapi, "Notification", one.json)

    errors = [
        client.get("/api/v1/subscriptions"),
        client.post("/api/v1/subscriptions", json={}, headers=headers),
        client.post(
            "/api/v1/subscriptions",
            json={"target_type": "line", "target_id": LINE},
            headers=headers,
        ),
        client.delete(f"/api/v1/subscriptions/{new_id()}", headers=headers),
        client.get(f"/api/v1/notifications/{new_id()}", headers=headers),
    ]
    assert [response.status_code for response in errors] == [401, 400, 409, 404, 404]
    for response in errors:
        assert_matches(openapi, "Error", response.json)


def test_consumed_event_schema_accepts_and_rejects_samples(event_schema, make_event, serialize):
    jsonschema.Draft202012Validator.check_schema(event_schema)
    validator = jsonschema.Draft202012Validator(event_schema)
    valid = json.loads(
        serialize(
            make_event(
                "core.trip.cancelled",
                {"trip_id": LINE, "line_id": LINE, "stop_ids": [LINE], "reason": "driver ill"},
            )
        )
    )
    # What the schema accepts, the consumer accepts; unknown fields are tolerated by both.
    for event in (valid, {**valid, "trace": "extra"}, {**valid, "data": {}}):
        assert validator.is_valid(event)
        parse_event(json.dumps(event))

    invalid = [
        {key: value for key, value in valid.items() if key != "event_id"},
        {**valid, "event_id": "42"},
        {**valid, "event_type": "TripCancelled"},
        {**valid, "data": []},
        {**valid, "correlation_id": ""},
    ]
    for event in invalid:
        assert not validator.is_valid(event)
        with pytest.raises(InvalidEvent):
            parse_event(json.dumps(event))

    # A malformed reference violates the contract; the consumer ignores it rather than failing.
    assert not validator.is_valid({**valid, "data": {"line_id": "7"}})
    assert not validator.is_valid({**valid, "data": {"stop_ids": "all"}})
    parse_event(json.dumps({**valid, "data": {"line_id": "7"}}))


def test_consumed_event_schema_is_compatible_with_the_core_envelope(make_event, serialize):
    envelope = json.loads((CONTRACTS / "events" / "core-event-v1.schema.json").read_text("utf-8"))
    event = json.loads(serialize(make_event("core.trip.cancelled", {"trip_id": LINE})))
    jsonschema.validate(event, envelope)
    parse_event(json.dumps(event))
