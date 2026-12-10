"""Contract documents in contracts/ are valid and their examples match them.

Requirements: NFR-COM-03, NFR-SEC-01.
"""

import copy
import re
import subprocess

import pytest
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validate_openapi

from notification.events.contract import handled_versions
from testsupport import contracts
from testsupport.event_compatibility import (
    check_event_contract_compatibility,
    event_contract_compatibility_issues,
    event_contract_validator,
    required_event_contract_base_revision,
    schema_compatibility_issues,
)

DOCUMENTS = contracts.documents()
EXAMPLES = [
    (contracts.relative(path), example_id, schema_uri, instance)
    for path in DOCUMENTS
    for example_id, schema_uri, instance in contracts.examples(path)
]

# Event catalogue of TD-012.
EVENT_TYPES = {
    "core.stop.created",
    "core.stop.updated",
    "core.stop.deactivated",
    "core.line.created",
    "core.line.updated",
    "core.line.deactivated",
    "core.schedule.published",
    "core.schedule.withdrawn",
    "core.trip.scheduled",
    "core.trip.updated",
    "core.trip.delayed",
    "core.trip.cancelled",
    "core.trip.diverted",
    "core.trip.withdrawn",
    "core.trip.reinstated",
    "core.disruption.registered",
    "core.disruption.updated",
    "core.disruption.resolved",
    "core.disruption.withdrawn",
    "core.account.deleted",
}
ENVELOPE = contracts.CONTRACTS / "events" / "core-event-v1.schema.json"
TRIP_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "trip-v1.schema.json")
ERROR_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "error-v1.schema.json")
TOKEN_SCHEMA = contracts.uri(contracts.CONTRACTS / "tokens" / "access-token-v1.schema.json")


def event_schemas() -> dict[tuple[str, int], tuple]:
    found = {}
    for path in sorted((contracts.CONTRACTS / "events").glob("*.schema.json")):
        if path == ENVELOPE:
            continue
        document = contracts.load(path)
        event_type = document["properties"]["event_type"]["const"]
        version = document["properties"]["event_version"]["const"]
        found[(event_type, version)] = (path, document)
    return found


def expected_consumers(event_type: str) -> list[str]:
    # TD-013: ticketing gets trip events; notification gets everything except core.trip.scheduled.
    if event_type == "core.trip.scheduled":
        return ["ticketing"]
    if event_type.startswith("core.trip."):
        return ["ticketing", "notification"]
    return ["notification"]


@pytest.mark.parametrize("path", DOCUMENTS, ids=[contracts.relative(p) for p in DOCUMENTS])
def test_nfr_com_03_contract_documents_are_valid(path):
    document = contracts.load(path)
    if contracts.is_openapi(document):
        validate_openapi(document, base_uri=contracts.uri(path))
    else:
        Draft202012Validator.check_schema(document)
    base = contracts.uri(path)
    for pointer, reference in contracts.references(document):
        try:
            contracts.resolve(reference, base)
        except Exception as error:  # noqa: BLE001 - report every unresolved reference by location
            where = f"{contracts.relative(path)}#{pointer}"
            pytest.fail(f"{where}: cannot resolve {reference}: {error}")


@pytest.mark.parametrize(
    "document, example_id, schema_uri, instance",
    EXAMPLES,
    ids=[f"{document}::{example_id}" for document, example_id, _, _ in EXAMPLES],
)
def test_nfr_com_03_contract_examples_validate(document, example_id, schema_uri, instance):
    problems = contracts.errors(schema_uri, instance)
    assert not problems, f"{document} example {example_id} is invalid: {problems}"


def test_nfr_com_03_every_event_type_has_schema():
    schemas = event_schemas()
    assert {event_type for event_type, _ in schemas} == EVENT_TYPES
    versions_by_event = {event_type: [] for event_type in EVENT_TYPES}
    for (event_type, version), (path, document) in schemas.items():
        versions_by_event[event_type].append(version)
        assert path.name == f"{event_type}-v{version}.schema.json"
        assert {"$ref": "core-event-v1.schema.json"} in document["allOf"], event_type
        assert document["properties"]["event_version"] == {"const": version}, event_type
        assert document["properties"]["data"]["$ref"].startswith("../schemas/"), event_type
        assert document["x-consumers"] == expected_consumers(event_type), event_type
        # core.trip.scheduled has a second example: the same trip, recomputed.
        expected_examples = 2 if event_type == "core.trip.scheduled" else 1
        assert len(document["examples"]) == expected_examples, event_type
        assert {example["event_type"] for example in document["examples"]} == {event_type}
    for event_type, versions in versions_by_event.items():
        assert sorted(versions) == list(range(1, max(versions) + 1)), event_type


def test_nfr_com_03_trip_events_share_trip_schema():
    for (event_type, version), (path, document) in event_schemas().items():
        if not event_type.startswith("core.trip."):
            continue
        if version != 1:
            continue
        data_uri, data_schema = contracts.resolve(
            document["properties"]["data"]["$ref"], contracts.uri(path)
        )
        assert [contracts.resolve(item["$ref"], data_uri)[0] for item in data_schema["allOf"]] == [
            TRIP_SCHEMA
        ], event_type
        assert set(data_schema.get("properties", {})) == {"cause_disruption_id"}, event_type
        assert "cause_disruption_id" not in data_schema.get("required", [])

    openapi = contracts.load(contracts.CORE_OPENAPI)
    base = contracts.uri(contracts.CORE_OPENAPI)
    single = openapi["paths"]["/api/v1/trips/{trip_id}"]["get"]["responses"]["200"]
    assert contracts.resolve(single["content"]["application/json"]["schema"]["$ref"], base)[0] == (
        TRIP_SCHEMA
    )
    page = openapi["components"]["schemas"]["TripPage"]["properties"]["items"]["items"]
    # Stored trips are the event's snapshot; ProjectedTrip is the only other item (ADR-017).
    stored, projected = page["oneOf"]
    assert contracts.resolve(stored["$ref"], base)[0] == TRIP_SCHEMA
    assert projected == {"$ref": "#/components/schemas/ProjectedTrip"}


def test_nfr_com_08_event_schema_compatibility_allows_optional_additions():
    previous = {
        "type": "object",
        "properties": {"trip_id": {"type": "string"}},
        "required": ["trip_id"],
    }
    candidate = copy.deepcopy(previous)
    candidate["properties"]["cause_disruption_id"] = {"type": "string"}
    assert schema_compatibility_issues(previous, candidate) == []


@pytest.mark.parametrize(
    "candidate, expected",
    [
        (
            {"type": "object", "properties": {}},
            "properties.trip_id was removed",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_identifier": {"type": "string"}},
            },
            "properties.trip_id was removed",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_id": {"type": "string"}},
                "required": ["trip_id"],
            },
            "required adds a required property",
        ),
        (
            {"type": "object", "properties": {"trip_id": {"type": "integer"}}},
            "type excludes a previously accepted type",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_id": {"type": "string", "enum": ["scheduled"]}},
            },
            "enum excludes a previously accepted value",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_id": {"type": "string", "minLength": 2}},
            },
            "minLength tightens a constraint",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_id": {"type": "string", "maxLength": 10}},
            },
            "maxLength tightens a constraint",
        ),
        (
            {
                "type": "object",
                "properties": {"trip_id": {"type": "string"}},
                "patternProperties": {"^trip_": {"type": "string"}},
            },
            "patternProperties changed to an unclassified keyword",
        ),
    ],
)
def test_nfr_com_08_event_schema_compatibility_rejects_breaking_changes(
    candidate, expected
):
    previous = {
        "type": "object",
        "properties": {
            "trip_id": {
                "type": "string",
                "enum": ["scheduled", "delayed"],
                "minLength": 1,
                "maxLength": 20,
            }
        },
    }
    assert any(expected in issue for issue in schema_compatibility_issues(previous, candidate))


def _compatibility_fixture():
    envelope_path = "contracts/events/core-event-v1.schema.json"
    event_v1_path = "contracts/events/core.trip.updated-v1.schema.json"
    envelope = {
        "type": "object",
        "required": [
            "event_id",
            "event_type",
            "event_version",
            "occurred_at",
            "producer",
            "correlation_id",
            "data",
        ],
        "properties": {
            "event_id": {"type": "string"},
            "event_type": {"type": "string"},
            "event_version": {"const": 1},
            "occurred_at": {"type": "string"},
            "producer": {"type": "string"},
            "correlation_id": {"type": "string"},
            "data": {"type": "object"},
        },
        "additionalProperties": False,
    }
    event_v1 = {
        "allOf": [{"$ref": "core-event-v1.schema.json"}],
        "properties": {
            "event_type": {"const": "core.trip.updated"},
            "event_version": {"const": 1},
            "producer": {"const": "core"},
            "data": {"$ref": "../schemas/trip-v1.schema.json"},
        },
        "examples": [
            {
                "event_id": "event-1",
                "event_type": "core.trip.updated",
                "event_version": 1,
                "occurred_at": "2026-01-01T00:00:00Z",
                "producer": "core",
                "correlation_id": "correlation-1",
                "data": {"trip_id": "trip-1"},
            }
        ],
    }
    documents = {
        envelope_path: envelope,
        event_v1_path: event_v1,
        "contracts/schemas/trip-v1.schema.json": {
            "type": "object",
            "required": ["trip_id"],
            "properties": {"trip_id": {"type": "string"}},
        },
    }
    return documents


def test_nfr_com_08_event_schema_compatibility_allows_a_new_version():
    previous = _compatibility_fixture()
    candidate = copy.deepcopy(previous)
    candidate["contracts/events/core-event-v1.schema.json"]["properties"][
        "event_version"
    ] = {"type": "integer", "minimum": 1}
    event_v2_path = "contracts/events/core.trip.updated-v2.schema.json"
    candidate[event_v2_path] = {
        "allOf": [{"$ref": "core-event-v1.schema.json"}],
        "properties": {
            "event_type": {"const": "core.trip.updated"},
            "event_version": {"const": 2},
            "producer": {"const": "core"},
            "data": {"$ref": "../schemas/trip-v2.schema.json"},
        },
        "examples": [
            {
                "event_id": "event-2",
                "event_type": "core.trip.updated",
                "event_version": 2,
                "occurred_at": "2026-01-01T00:00:00Z",
                "producer": "core",
                "correlation_id": "correlation-1",
                "data": {"trip_id": "trip-1", "revision": 2},
            }
        ],
    }
    candidate["contracts/schemas/trip-v2.schema.json"] = {
        "type": "object",
        "required": ["trip_id", "revision"],
        "properties": {
            "trip_id": {"type": "string"},
            "revision": {"type": "integer"},
        },
    }
    assert event_contract_compatibility_issues(previous, candidate) == []
    validator = event_contract_validator(candidate, event_v2_path)
    assert list(validator.iter_errors(candidate[event_v2_path]["examples"][0])) == []


def test_nfr_com_08_event_schema_compatibility_checks_referenced_payloads():
    previous = _compatibility_fixture()
    candidate = copy.deepcopy(previous)
    candidate["contracts/schemas/trip-v1.schema.json"]["required"].append("revision")
    candidate["contracts/schemas/trip-v1.schema.json"]["properties"]["revision"] = {
        "type": "integer"
    }
    issues = event_contract_compatibility_issues(previous, candidate)
    assert any("required adds a required property" in issue for issue in issues)


def test_nfr_com_08_event_compatibility_gate():
    base_revision = required_event_contract_base_revision()
    issues = check_event_contract_compatibility(base_revision)
    assert not issues, "\n".join(issues)


def test_nfr_com_08_event_compatibility_gate_fails_without_base(monkeypatch):
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("EVENT_CONTRACT_BASE_REF", raising=False)
    with pytest.raises(RuntimeError, match="EVENT_CONTRACT_BASE_REF is required"):
        required_event_contract_base_revision()


def test_nfr_com_08_event_compatibility_gate_fails_without_base_history():
    with pytest.raises(subprocess.CalledProcessError):
        check_event_contract_compatibility("0" * 40)


def test_nfr_com_03_errors_use_shared_shape():
    assert_errors_use_shared_shape(contracts.CORE_OPENAPI)


def test_nfr_com_03_notification_errors_use_shared_shape():
    assert_errors_use_shared_shape(contracts.NOTIFICATION_OPENAPI)


def assert_errors_use_shared_shape(openapi) -> None:
    document = contracts.load(openapi)
    base = contracts.uri(openapi)
    for path, method, operation in contracts.operations(document):
        for status, response in operation["responses"].items():
            if int(status) < 400:
                continue
            _, resolved = contracts.response_object(document, response)
            media = resolved["content"]["application/json"]
            where = f"{method.upper()} {path} {status}"
            assert contracts.resolve(media["schema"]["$ref"], base)[0] == ERROR_SCHEMA, where
            codes = error_codes(media)
            assert codes, where
            for code in codes:
                assert re.fullmatch(r"[A-Z][A-Z0-9_]*", code), where


def test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases():
    document = contracts.load(contracts.CORE_OPENAPI)
    checked = 0
    for path, method, operation in contracts.operations(document):
        admin = path.startswith("/api/v1/admin/")
        account_specific = path.startswith("/api/v1/accounts/me")
        where = f"{method.upper()} {path}"
        security = operation.get("security", document.get("security", []))
        if not (admin or account_specific):
            assert security == [], f"{where} is public and must not require a token"
            continue

        checked += 1
        assert security == [{"bearerAuth": ["staff"] if admin else []}], where
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", where
        if admin:
            assert error_code(document, operation, "403") == "FORBIDDEN", where
    assert checked > 0


def test_nfr_sec_01_notification_endpoints_require_passenger_token():
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    checked = 0
    for path, method, operation in contracts.operations(document):
        where = f"{method.upper()} {path}"
        security = operation.get("security", document.get("security", []))
        if not path.startswith("/api/v1/"):
            assert security == [], f"{where} is a runtime endpoint and must not require a token"
            continue

        checked += 1
        assert security == [{"bearerAuth": ["passenger"]}], where
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", where
        assert error_code(document, operation, "403") == "FORBIDDEN", where
    assert checked == 13


def error_codes(media: dict) -> list[str]:
    """Error codes of a media type's `example`, or of each of its named `examples`."""
    if "example" in media:
        return [media["example"]["error"]["code"]]
    return [example["value"]["error"]["code"] for example in media.get("examples", {}).values()]


def response_codes(document: dict, operation: dict, status: str) -> list[str]:
    response = operation["responses"].get(status)
    if response is None:
        return []
    _, resolved = contracts.response_object(document, response)
    return error_codes(resolved["content"]["application/json"])


def error_code(document: dict, operation: dict, status: str) -> str | None:
    codes = response_codes(document, operation, status)
    assert len(codes) <= 1, codes
    return codes[0] if codes else None


def notification_examples(node) -> list[dict]:
    """Every stored notification shown in an example, wherever it sits (single, page item)."""
    if isinstance(node, dict):
        if {"change_type", "snapshot"} <= set(node):
            return [node]
        return [found for value in node.values() for found in notification_examples(value)]
    if isinstance(node, list):
        return [found for item in node for found in notification_examples(item)]
    return []


# Each Notification names the event_version of its snapshot (add-notification-history TD-010).
# Its branches follow the versions notification's worker handles: v1 for every change type, and
# v2 for line and stop changes (accept-network-events-v2 TD-001, TD-003). event_schemas() is keyed
# by type and version (#102). Every event type routed to notification has a BASE_EVENT_VERSION.
BASE_EVENT_VERSION = 1


def event_data_schema_uri(event_type: str, version: int = BASE_EVENT_VERSION) -> str:
    path, document = event_schemas()[(event_type, version)]
    return contracts.resolve(document["properties"]["data"]["$ref"], contracts.uri(path))[0]


def test_nfr_com_03_notification_example_snapshots_match_core_schemas():
    # Checked against the event contracts themselves, not against the mapping inside Notification.
    path = contracts.NOTIFICATION_OPENAPI
    found = [
        notification
        for _, _, instance in contracts.examples(path)
        for notification in notification_examples(instance)
    ]
    assert len(found) >= 3
    for notification in found:
        schema_uri = event_data_schema_uri(
            notification["change_type"], notification["event_version"]
        )
        problems = contracts.errors(schema_uri, notification["snapshot"])
        assert not problems, f"{notification['notification_id']}: {problems}"


def test_nfr_com_03_notification_snapshot_schema_follows_event_contracts():
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    base = contracts.uri(contracts.NOTIFICATION_OPENAPI)
    schemas = document["components"]["schemas"]
    change_types = schemas["ChangeType"]["enum"]
    mapped = []
    for branch in schemas["Notification"]["oneOf"]:
        snapshot_uri = contracts.resolve(branch["properties"]["snapshot"]["$ref"], base)[0]
        version = branch["properties"]["event_version"]["const"]
        for change_type in branch["properties"]["change_type"]["enum"]:
            pair = (change_type, version)
            mapped.append(pair)
            assert snapshot_uri == event_data_schema_uri(*pair), pair
            _, event = event_schemas()[pair]
            assert "notification" in event["x-consumers"], pair
    # One branch per change type and version the worker handles, and no other.
    handled = [(kind, v) for kind in change_types for v in handled_versions(kind)]
    assert sorted(mapped) == sorted(handled)
    assert {v for _, v in mapped} == {1, 2}
    # Creations and account deletion reach notification but never notify a passenger (TD-003).
    routed = {
        event_type
        for (event_type, version), (_, event) in event_schemas().items()
        if version == BASE_EVENT_VERSION and "notification" in event["x-consumers"]
    }
    assert routed - set(change_types) == {
        "core.stop.created",
        "core.line.created",
        "core.account.deleted",
    }


def test_nfr_mnt_02_notification_change_types_match_database():
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    migration = contracts.REPO_ROOT / "notification" / "migrations" / "004_notifications.sql"
    in_database = set(re.findall(r"'(core\.[a-z_]+\.[a-z_]+)'", migration.read_text()))
    assert in_database == set(document["components"]["schemas"]["ChangeType"]["enum"])


NOTIFICATION_SCHEMAS = f"{contracts.uri(contracts.NOTIFICATION_OPENAPI)}#/components/schemas"
# add-notification-read-state TD-003: operation -> (path, method, error codes besides 401, 403
# and 503, schema of the 200 answer).
READ_STATE_OPERATIONS = {
    "markNotificationRead": (
        "/api/v1/notifications/{notification_id}/read",
        "post",
        {"400": "VALIDATION_ERROR", "404": "NOTIFICATION_NOT_FOUND"},
        "Notification",
    ),
    "markNotificationsRead": (
        "/api/v1/notifications/read",
        "post",
        {"400": "VALIDATION_ERROR"},
        "UnreadNotificationCount",
    ),
    "getUnreadNotificationCount": (
        "/api/v1/notifications/unread-count",
        "get",
        {},
        "UnreadNotificationCount",
    ),
}


def test_fr_not_06_read_state_operations_declared():
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    for operation_id, (path, method, errors, schema) in READ_STATE_OPERATIONS.items():
        operation = document["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert operation["x-feature"] == "FEAT-NOT-06", operation_id
        assert operation["x-consumers"] == ["web"], operation_id
        assert operation["security"] == [{"bearerAuth": ["passenger"]}], operation_id
        declared = {
            status: error_code(document, operation, status)
            for status in operation["responses"]
            if int(status) >= 400
        }
        expected = {
            "401": "AUTHENTICATION_REQUIRED",
            "403": "FORBIDDEN",
            "503": "DEPENDENCY_UNAVAILABLE",
            **errors,
        }
        assert declared == expected, operation_id
        answer = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert answer == {"$ref": f"#/components/schemas/{schema}"}, operation_id
    mark_up_to = document["paths"]["/api/v1/notifications/read"]["post"]
    assert mark_up_to["requestBody"]["required"] is True


@pytest.mark.parametrize(
    "body",
    [
        {"up_to": "2026-10-25T01:30:00"},
        {"up_to": "2026-10-25T01:30:00+01:00"},
        {"up_to": "2026-10-25T01:30:00+00:00"},
        {"up_to": "2026-10-25T01:30:00.1234567Z"},
        {},
        {"up_to": "2026-10-25T00:30:00Z", "ids": []},
    ],
)
def test_nfr_dat_03_mark_read_up_to_takes_only_a_utc_instant(body):
    assert contracts.errors(f"{NOTIFICATION_SCHEMAS}/MarkNotificationsRead", body)


def test_nfr_dat_03_read_at_is_a_utc_instant_or_null():
    schema = f"{NOTIFICATION_SCHEMAS}/Notification/properties/read_at"
    assert not contracts.errors(schema, None)
    assert not contracts.errors(schema, "2026-10-25T01:30:00.448910Z")
    assert contracts.errors(schema, "2026-10-25T01:30:00+00:00")


def test_nfr_com_08_notification_keeps_previous_fields():
    # A client built before the read state keeps every field, parameter and request it used:
    # read_at and the three operations are additions only (add-notification-read-state TD-007).
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    notification = document["components"]["schemas"]["Notification"]
    common = "../schemas/common-v1.schema.json#/$defs"
    previous = {
        "notification_id": {"$ref": f"{common}/uuid"},
        "event_type": {"$ref": "#/components/schemas/EventType"},
        "change_type": {"$ref": "#/components/schemas/ChangeType"},
        "event_version": {"type": "integer", "minimum": 1},
        "occurred_at": {"$ref": f"{common}/utc_instant"},
        "delivered_at": {"$ref": f"{common}/utc_instant"},
        "snapshot": {"type": "object"},
    }
    for field, shape in previous.items():
        declared = notification["properties"][field]
        assert {key: declared[key] for key in shape} == shape, field
    assert set(previous) | {"read_at"} == set(notification["required"])

    history = document["paths"]["/api/v1/notifications"]["get"]
    assert [(p["name"], p["schema"]) for p in history["parameters"]] == [
        ("cursor", {"type": "string", "minLength": 1}),
        ("limit", {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}),
    ]
    one = document["paths"]["/api/v1/notifications/{notification_id}"]
    assert one["parameters"] == [{"$ref": "#/components/parameters/NotificationId"}]
    for operation in (history, one["get"]):
        assert "requestBody" not in operation
        assert operation["x-implemented"] is True


def test_nfr_com_03_login_declares_invalid_credentials():
    document = contracts.load(contracts.CORE_OPENAPI)
    login = document["paths"]["/api/v1/sessions"]["post"]
    assert error_code(document, login, "401") == "INVALID_CREDENTIALS"
    assert "200" in login["responses"]


def token_claims(**changes) -> dict:
    schema = contracts.load(contracts.CONTRACTS / "tokens" / "access-token-v1.schema.json")
    claims = copy.deepcopy(schema["examples"][0])
    claims.update(changes)
    return claims


def test_nfr_sec_01_token_claims_accept_valid_claims():
    claims = token_claims(role="passenger", iat=1796385600, exp=1796385600 + 1800)
    assert contracts.errors(TOKEN_SCHEMA, claims) == []
    assert contracts.errors(TOKEN_SCHEMA, token_claims(role="staff")) == []


def test_nfr_sec_01_token_claims_reject_personal_data_and_unknown_role():
    assert contracts.errors(TOKEN_SCHEMA, token_claims(email="ana@example.org"))
    assert contracts.errors(TOKEN_SCHEMA, token_claims(name="Ana"))
    assert contracts.errors(TOKEN_SCHEMA, token_claims(role="admin"))
    assert contracts.errors(TOKEN_SCHEMA, token_claims(iss="ticketing"))


def test_nfr_sec_01_token_schema_matches_adr_005():
    schema = contracts.load(contracts.CONTRACTS / "tokens" / "access-token-v1.schema.json")
    adr_path = contracts.REPO_ROOT / "docs" / "adr" / "005-token-signing.md"
    adr = adr_path.read_text(encoding="utf-8")
    assert schema["x-jwt-header"]["alg"] == "RS256" and "RS256" in adr
    assert schema["x-lifetime-seconds"] == 1800 and "30 minutes" in adr
    assert set(schema["required"]) == {"sub", "role", "iss", "aud", "iat", "exp"}
    for claim in schema["required"]:
        assert f"`{claim}`" in adr, claim
    assert schema["properties"]["iss"] == {"const": "core"} and "(`core`)" in adr
    assert schema["properties"]["aud"] == {"const": "metroisjustabus"}
    assert "(`metroisjustabus`)" in adr
    assert schema["properties"]["role"] == {"enum": ["passenger", "staff"]}
    assert schema["additionalProperties"] is False


ACCOUNT_OPERATIONS = {
    "createSession": ("/api/v1/sessions", "post"),
    "registerAccount": ("/api/v1/accounts", "post"),
    "getOwnAccount": ("/api/v1/accounts/me", "get"),
    "updateOwnAccount": ("/api/v1/accounts/me", "patch"),
    "deleteOwnAccount": ("/api/v1/accounts/me", "delete"),
    "changeOwnPassword": ("/api/v1/accounts/me/password", "post"),
}


def test_fr_acc_05_delete_own_account_contract_declares_forbidden():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, method) in ACCOUNT_OPERATIONS.items():
        operation = document["paths"][path][method]
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id

    delete = document["paths"]["/api/v1/accounts/me"]["delete"]
    assert error_code(document, delete, "401") == "AUTHENTICATION_REQUIRED"
    assert error_code(document, delete, "403") == "FORBIDDEN"
    assert error_code(document, delete, "503") == "DEPENDENCY_UNAVAILABLE"
    assert "staff" in delete["responses"]["403"]["description"].lower()


def test_fr_acc_03_change_own_password_contract():
    document = contracts.load(contracts.CORE_OPENAPI)
    change = document["paths"]["/api/v1/accounts/me/password"]["post"]
    assert change["security"] == [{"bearerAuth": []}]  # passenger and staff alike (TD-001)
    assert set(change["responses"]) == {"204", "400", "401", "422", "503"}
    assert "content" not in change["responses"]["204"]
    expected = {
        "400": "VALIDATION_ERROR",
        "401": "AUTHENTICATION_REQUIRED",
        "503": "DEPENDENCY_UNAVAILABLE",
    }
    for status, code in expected.items():
        assert error_code(document, change, status) == code, status
    # Not 401: the token is valid (TD-002). An unchanged password is a business rule too (TD-001).
    assert sorted(response_codes(document, change, "422")) == [
        "CURRENT_PASSWORD_INCORRECT",
        "PASSWORD_UNCHANGED",
    ]
    # Earlier tokens are not revoked (TD-005); clients must be able to tell the user.
    assert "stay valid until they expire" in " ".join(change["description"].split())

    schema = f"{CORE_SCHEMAS}/PasswordChange"
    valid = {"current_password": "x", "new_password": "y" * 12}
    assert contracts.errors(schema, valid) == []
    assert contracts.errors(schema, dict(valid, new_password="y" * 200)) == []
    for invalid in (
        dict(valid, new_password="y" * 11),
        dict(valid, new_password="y" * 201),
        dict(valid, current_password=""),
        dict(valid, current_password="x" * 201),
        dict(valid, current_password=12345678),
        {"new_password": "y" * 12},
        {"current_password": "x"},
        {},
        dict(valid, email="ana@example.org"),
    ):
        assert contracts.errors(schema, invalid), invalid


STAFF_ACCOUNT_OPERATIONS = {
    "createStaffAccount": "post",
    "listStaffAccounts": "get",
}


def test_fr_acc_04_staff_account_operations_staff_only():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, method in STAFF_ACCOUNT_OPERATIONS.items():
        operation = admin_operation(document, "accounts", method)
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-02", operation_id
        assert operation["x-consumers"] == ["web"], operation_id
        assert operation["security"] == [{"bearerAuth": ["staff"]}], operation_id
        assert error_code(document, operation, "400") == "VALIDATION_ERROR", operation_id
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", operation_id
        assert error_code(document, operation, "403") == "FORBIDDEN", operation_id
        assert error_code(document, operation, "503") == "DEPENDENCY_UNAVAILABLE", operation_id
        assert "no password" in operation["description"].lower(), operation_id

    create = admin_operation(document, "accounts", "post")
    assert sorted(create["responses"]) == ["201", "400", "401", "403", "409", "503"]
    assert error_code(document, create, "409") == "EMAIL_ALREADY_REGISTERED"
    created = create["responses"]["201"]["content"]["application/json"]
    assert created["schema"] == {"$ref": "#/components/schemas/Account"}
    assert created["example"]["role"] == "staff"
    # TD-002, TD-003: the description promises no promotion and a 409 on retry.
    for rule in ("never promoted", "retry after a lost response answers 409"):
        assert rule in create["description"], rule

    listing = admin_operation(document, "accounts", "get")
    assert sorted(listing["responses"]) == ["200", "400", "401", "403", "503"]
    (role,) = listing["parameters"]
    assert role == {"name": "role", "in": "query", "required": True, "schema": {"enum": ["staff"]}}
    schema = listing["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/StaffAccountList"}
    page = document["components"]["schemas"]["StaffAccountList"]
    assert page["required"] == ["items"]
    assert page["properties"]["items"]["items"] == {"$ref": "#/components/schemas/Account"}


def test_fr_acc_04_staff_account_creation_has_no_role_field():
    document = contracts.load(contracts.CORE_OPENAPI)
    schemas = document["components"]["schemas"]
    creation = schemas["StaffAccountCreation"]
    # TD-001: the same fields and limits as registration, and the role cannot be chosen.
    shape = ("type", "required", "additionalProperties", "properties")
    assert {key: creation[key] for key in shape} == schemas["AccountRegistration"]
    assert "role" not in creation["properties"]

    schema = f"{CORE_SCHEMAS}/StaffAccountCreation"
    valid = {"email": "rui@example.org", "password": "x" * 12, "display_name": "Rui"}
    assert contracts.errors(schema, valid) == []
    assert contracts.errors(schema, {**valid, "role": "staff"})
    assert contracts.errors(schema, {**valid, "password": "x" * 11})
    # NFR-SEC-08: the account returned by both operations has no password field.
    assert not {"password", "password_hash"} & set(schemas["Account"]["properties"])


CORE_SCHEMAS = f"{contracts.uri(contracts.CORE_OPENAPI)}#/components/schemas"
STOP_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "stop-v2.schema.json")


def test_fr_net_01_stop_contract_requires_coordinates():
    valid = {"name": "Rossio", "latitude": 38.714, "longitude": -9.139}
    assert contracts.errors(f"{CORE_SCHEMAS}/StopInput", valid) == []
    without_latitude = {"name": "Rossio", "longitude": -9.139}
    assert contracts.errors(f"{CORE_SCHEMAS}/StopInput", without_latitude)
    assert contracts.errors(f"{CORE_SCHEMAS}/StopInput", {**valid, "longitude": None})
    assert contracts.errors(f"{CORE_SCHEMAS}/StopUpdate", {"latitude": None})

    stop = contracts.load(contracts.CONTRACTS / "schemas" / "stop-v2.schema.json")["examples"][0]
    assert contracts.errors(STOP_SCHEMA, stop) == []
    assert contracts.errors(STOP_SCHEMA, {**stop, "latitude": None})
    assert contracts.errors(STOP_SCHEMA, {**stop, "longitude": None})


LINE_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "line-v2.schema.json")


def test_fr_net_02_line_contract_takes_travel_times():
    a, b = "738985b6-f41c-4484-8e96-2bc80d79c5bf", "ac755c98-3dba-4d79-ac7a-3a286d0e8c24"
    stops = [{"stop_id": a, "travel_minutes": 0}, {"stop_id": b, "travel_minutes": 4}]
    valid = {"code": "3", "name": "Praça do Comércio - Alcântara", "stops": stops}
    assert contracts.errors(f"{CORE_SCHEMAS}/LineInput", valid) == []
    assert contracts.errors(f"{CORE_SCHEMAS}/LineUpdate", {"stops": stops}) == []
    old_input = {"code": "3", "name": "Praça do Comércio - Alcântara", "stop_ids": [a, b]}
    assert contracts.errors(f"{CORE_SCHEMAS}/LineInput", old_input)
    assert contracts.errors(f"{CORE_SCHEMAS}/LineUpdate", {"stop_ids": [a, b]})
    without_time = [stops[0], {"stop_id": b}]
    assert contracts.errors(f"{CORE_SCHEMAS}/LineInput", {**valid, "stops": without_time})
    for minutes in (2.5, -1, 1441):
        invalid = [stops[0], {"stop_id": b, "travel_minutes": minutes}]
        assert contracts.errors(f"{CORE_SCHEMAS}/LineInput", {**valid, "stops": invalid}), minutes
        assert contracts.errors(f"{CORE_SCHEMAS}/LineUpdate", {"stops": invalid}), minutes
    longest = [stops[0], {"stop_id": b, "travel_minutes": 1440}]
    assert contracts.errors(f"{CORE_SCHEMAS}/LineInput", {**valid, "stops": longest}) == []

    line = contracts.load(contracts.CONTRACTS / "schemas" / "line-v2.schema.json")["examples"][0]
    assert contracts.errors(LINE_SCHEMA, line) == []
    untimed = {**line, "stops": [{"sequence": 1, "stop_id": a}, {"sequence": 2, "stop_id": b}]}
    assert contracts.errors(LINE_SCHEMA, untimed)
    *earlier, last = line["stops"]
    for minutes, valid_time in ((1440, True), (1441, False)):
        timed = {**line, "stops": [*earlier, {**last, "travel_minutes": minutes}]}
        assert (contracts.errors(LINE_SCHEMA, timed) == []) is valid_time, minutes


NETWORK_SNAPSHOTS = {"core.stop": "stop", "core.line": "line"}


def test_nfr_com_08_network_events_have_v2_schemas():
    schemas = event_schemas()
    for prefix, entity in NETWORK_SNAPSHOTS.items():
        for action in ("created", "updated", "deactivated"):
            event_type = f"{prefix}.{action}"
            assert (event_type, 2) in schemas, event_type
            _, document = schemas[(event_type, 2)]
            assert document["properties"]["data"] == {
                "$ref": f"../schemas/{entity}-v2.schema.json"
            }, event_type
            assert document["examples"][0]["event_version"] == 2, event_type
            _, previous = schemas[(event_type, 1)]
            assert document["x-consumers"] == previous["x-consumers"], event_type
            assert document["x-queues"] == previous["x-queues"], event_type

def admin_operation(document: dict, path: str, method: str) -> dict:
    return document["paths"][f"/api/v1/admin/{path}"][method]


def test_fr_net_02_line_operations_declare_in_use_and_not_active():
    document = contracts.load(contracts.CORE_OPENAPI)
    deactivate = admin_operation(document, "lines/{line_id}/deactivation", "post")
    assert error_code(document, deactivate, "422") == "LINE_IN_USE"
    assert "200 with the current state" in deactivate["description"]
    update = admin_operation(document, "lines/{line_id}", "patch")
    assert sorted(response_codes(document, update, "422")) == ["LINE_NOT_ACTIVE", "STOP_NOT_ACTIVE"]
    assert error_code(document, admin_operation(document, "lines", "post"), "422") == (
        "STOP_NOT_ACTIVE"
    )
    assert "LineNotActive" in document["components"]["responses"]


def test_fr_net_01_update_stop_declares_stop_not_active():
    document = contracts.load(contracts.CORE_OPENAPI)
    update = admin_operation(document, "stops/{stop_id}", "patch")
    assert error_code(document, update, "422") == "STOP_NOT_ACTIVE"
    assert error_code(document, update, "404") == "STOP_NOT_FOUND"
    deactivate = admin_operation(document, "stops/{stop_id}/deactivation", "post")
    assert error_code(document, deactivate, "422") == "STOP_IN_USE"
    assert "200 with the current state" in deactivate["description"]
    for rule in ("active line", "scheduled trip", "alternative stop", "resolved nor withdrawn"):
        assert rule in deactivate["description"], rule


def test_fr_net_07_line_update_contract_has_no_code():
    update = f"{CORE_SCHEMAS}/LineUpdate"
    assert contracts.errors(update, {"name": "Praça do Comércio - Belém"}) == []
    assert contracts.errors(update, {"code": "15F"})
    document = contracts.load(contracts.CORE_OPENAPI)
    operation = admin_operation(document, "lines/{line_id}", "patch")
    assert response_codes(document, operation, "409") == ["CONCURRENT_CHANGE"]
    assert "code is fixed at creation" in operation["description"]


LOCKING_NETWORK_OPERATIONS = {
    "updateStop": ["CONCURRENT_CHANGE"],
    "deactivateStop": ["CONCURRENT_CHANGE"],
    "createLine": ["CONCURRENT_CHANGE", "LINE_CODE_TAKEN"],
    "updateLine": ["CONCURRENT_CHANGE"],
    "deactivateLine": ["CONCURRENT_CHANGE"],
}


def test_nfr_rel_03_locking_operations_declare_concurrent_change():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, codes in LOCKING_NETWORK_OPERATIONS.items():
        operation = admin_operation(document, *ADMIN_NETWORK_OPERATIONS[operation_id])
        assert sorted(response_codes(document, operation, "409")) == codes, operation_id
    # createStop locks nothing, so it has no lock wait to run out (TD-012).
    create_stop = admin_operation(document, *ADMIN_NETWORK_OPERATIONS["createStop"])
    assert response_codes(document, create_stop, "409") == []


ADMIN_NETWORK_OPERATIONS = {
    "listAdminStops": ("stops", "get"),
    "createStop": ("stops", "post"),
    "updateStop": ("stops/{stop_id}", "patch"),
    "deactivateStop": ("stops/{stop_id}/deactivation", "post"),
    "listAdminLines": ("lines", "get"),
    "createLine": ("lines", "post"),
    "updateLine": ("lines/{line_id}", "patch"),
    "deactivateLine": ("lines/{line_id}/deactivation", "post"),
}


def test_fr_net_01_admin_network_operations_implemented_and_staff_only():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, method) in ADMIN_NETWORK_OPERATIONS.items():
        operation = admin_operation(document, path, method)
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-03", operation_id
        assert operation["security"] == [{"bearerAuth": ["staff"]}], operation_id
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", operation_id
        assert error_code(document, operation, "403") == "FORBIDDEN", operation_id

    for path in ("stops", "lines"):
        listing = admin_operation(document, path, "get")
        (status,) = [contracts.response_object(document, p)[1] for p in listing["parameters"]]
        assert status["name"] == "status" and status["in"] == "query"
        assert status["schema"] == {"enum": ["active", "deactivated"]}
        assert error_code(document, listing, "400") == "VALIDATION_ERROR"


SCHEDULE_INPUT = {
    "line_id": "a5b13220-b950-4065-9009-2f59b6881e59",
    "name": "Line 3 weekdays, December",
    "days_of_week": [1, 2, 3, 4, 5],
    "valid_from": "2026-12-01",
    "valid_to": "2026-12-31",
    "priority": 0,
    "trips": [{"departure": "07:15", "capacity": 80}],
}


def test_fr_net_03_schedule_contract_takes_departures():
    schedule_input = f"{CORE_SCHEMAS}/ScheduleInput"
    assert contracts.errors(schedule_input, SCHEDULE_INPUT) == []
    double_run = [{"departure": "08:00", "capacity": 80}, {"departure": "08:00", "capacity": 60}]
    assert contracts.errors(schedule_input, {**SCHEDULE_INPUT, "trips": double_run}) == []
    copied = {"capacity": 80, "stop_times": [{"sequence": 1, "local_time": "07:15"}]}
    invalid_trips = [
        copied,
        {"departure": "07:15", "capacity": 80, "stop_times": []},
        {"departure": "24:00", "capacity": 80},
        {"departure": "7:15", "capacity": 80},
        {"departure": "07:15", "capacity": 0},
        {"departure": "07:15"},
        {"capacity": 80},
    ]
    for trip in invalid_trips:
        assert contracts.errors(schedule_input, {**SCHEDULE_INPUT, "trips": [trip]}), trip
    for departure, valid in (("00:00", True), ("23:59", True), ("24:00", False)):
        trips = [{"departure": departure, "capacity": 1}]
        problems = contracts.errors(schedule_input, {**SCHEDULE_INPUT, "trips": trips})
        assert (problems == []) is valid, departure

    template_trip = f"{CORE_SCHEMAS}/TemplateTrip"
    stop_id = "738985b6-f41c-4484-8e96-2bc80d79c5bf"
    trip = {
        "schedule_trip_id": "be9cf72e-1232-464f-aa8c-d252ae80e51b",
        "departure": "23:30",
        "capacity": 80,
        "stop_times": [{"sequence": 1, "stop_id": stop_id, "local_time": "24:45"}],
    }
    assert contracts.errors(template_trip, trip) == []
    assert contracts.errors(template_trip, {k: v for k, v in trip.items() if k != "departure"})
    without_stop = [{"sequence": 1, "local_time": "24:45"}]
    assert contracts.errors(template_trip, {**trip, "stop_times": without_stop})
    detail = contracts.load(contracts.CORE_OPENAPI)["components"]["schemas"]["ScheduleDetail"]
    assert "stops" not in detail["properties"] and detail["required"] == ["trips"]


SCHEDULE_OPERATIONS = {
    "listSchedules": ("schedules", "get", {}),
    "createSchedule": (
        "schedules",
        "post",
        {"404": ["LINE_NOT_FOUND"], "422": ["INVALID_SCHEDULE", "LINE_NOT_ACTIVE"]},
    ),
    "getSchedule": ("schedules/{schedule_id}", "get", {"404": ["SCHEDULE_NOT_FOUND"]}),
    "publishSchedule": (
        "schedules/{schedule_id}/publication",
        "post",
        {
            "404": ["SCHEDULE_NOT_FOUND"],
            "409": ["SCHEDULE_CONFLICT"],
            "422": ["INVALID_SCHEDULE", "LINE_NOT_ACTIVE", "SCHEDULE_STATE_INVALID"],
        },
    ),
    "withdrawSchedule": (
        "schedules/{schedule_id}/withdrawal",
        "post",
        {"404": ["SCHEDULE_NOT_FOUND"], "422": []},
    ),
    "overrideTripCapacity": (
        "trips/{trip_id}/capacity",
        "put",
        {"404": ["TRIP_NOT_FOUND"], "422": ["TRIP_STATE_INVALID"]},
    ),
}


def test_fr_net_04_schedule_operations_implemented_and_declare_errors():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, method, codes) in SCHEDULE_OPERATIONS.items():
        operation = admin_operation(document, path, method)
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-04", operation_id
        assert operation["security"] == [{"bearerAuth": ["staff"]}], operation_id
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", operation_id
        assert error_code(document, operation, "403") == "FORBIDDEN", operation_id
        for status, expected in codes.items():
            declared = sorted(response_codes(document, operation, status))
            assert declared == expected, (operation_id, status)

    publish = admin_operation(document, "schedules/{schedule_id}/publication", "post")
    assert "200 with its current state" in publish["description"]
    assert "today" in publish["description"] and "reinstated" in publish["description"]
    withdraw = admin_operation(document, "schedules/{schedule_id}/withdrawal", "post")
    assert "no event" in withdraw["description"] and "200 with the current state" in (
        withdraw["description"]
    )
    assert "recomputed" in withdraw["description"]
    capacity = admin_operation(document, "trips/{trip_id}/capacity", "put")
    assert "no event" in capacity["description"]


SUMMARY_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "schedule-summary-v2.schema.json")


def test_fr_net_06_schedule_summary_has_no_outdated_flag():
    summary = contracts.load(contracts.CONTRACTS / "schemas" / "schedule-summary-v2.schema.json")
    assert "outdated" not in summary["required"]
    assert "outdated" not in summary["properties"]
    for example in summary["examples"]:
        assert "outdated" not in example
        assert contracts.errors(SUMMARY_SCHEMA, example) == []
    schemas = event_schemas()
    for event_type in ("core.schedule.published", "core.schedule.withdrawn"):
        path, document = schemas[(event_type, 2)]
        data_ref = document["properties"]["data"]["$ref"]
        assert data_ref == "../schemas/schedule-summary-v2.schema.json", event_type
        for example in document["examples"]:
            assert "outdated" not in example["data"], event_type
            assert contracts.errors(contracts.uri(path), example) == [], event_type

    path, document = schemas[("core.trip.scheduled", 1)]
    generated, recomputed = document["examples"]
    assert recomputed["data"]["trip_id"] == generated["data"]["trip_id"]
    assert recomputed["data"]["updated_at"] > generated["data"]["updated_at"]
    assert recomputed["occurred_at"] == recomputed["data"]["updated_at"]
    assert recomputed["event_id"] != generated["event_id"]
    assert contracts.errors(contracts.uri(path), recomputed) == []


CONSULTATION_OPERATIONS = {
    "listLines": ("/api/v1/lines", {"404": None, "400": None}),
    "getLine": ("/api/v1/lines/{line_id}", {"404": "LINE_NOT_FOUND", "400": "VALIDATION_ERROR"}),
    "listStops": ("/api/v1/stops", {"404": None, "400": "VALIDATION_ERROR"}),
    "getStop": ("/api/v1/stops/{stop_id}", {"404": "STOP_NOT_FOUND", "400": "VALIDATION_ERROR"}),
    "getLineTimetable": (
        "/api/v1/lines/{line_id}/timetable",
        {"404": "LINE_NOT_FOUND", "400": "VALIDATION_ERROR"},
    ),
    "listStopDepartures": (
        "/api/v1/stops/{stop_id}/departures",
        {"404": "STOP_NOT_FOUND", "400": "VALIDATION_ERROR"},
    ),
    "listDisruptions": ("/api/v1/disruptions", {"404": None, "400": "VALIDATION_ERROR"}),
}


def test_fr_inf_09_consultation_operations_public_and_implemented():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, codes) in CONSULTATION_OPERATIONS.items():
        operation = document["paths"][path]["get"]
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-05", operation_id
        # No security requirement: the document's `security: []` applies (FR-INF-09).
        assert "security" not in operation, operation_id
        assert error_code(document, operation, "503") == "DEPENDENCY_UNAVAILABLE", operation_id
        for status, expected in codes.items():
            assert error_code(document, operation, status) == expected, (operation_id, status)
    assert document["security"] == []

    lines, stops = (document["paths"][path]["get"] for path in ("/api/v1/lines", "/api/v1/stops"))
    assert "active lines only" in lines["description"]
    assert "active stops only" in stops["description"] and "literally" in stops["description"]
    for path in ("/api/v1/lines/{line_id}", "/api/v1/stops/{stop_id}"):
        assert "deactivated" in document["paths"][path]["get"]["description"], path
    timetable = document["paths"]["/api/v1/lines/{line_id}/timetable"]["get"]["description"]
    assert "Lisbon calendar day" in timetable and "past midnight" in timetable
    departures = document["paths"]["/api/v1/stops/{stop_id}/departures"]["get"]["description"]
    assert "Withdrawn trips are left out" in departures and "last stop" in departures
    disruptions = document["paths"]["/api/v1/disruptions"]["get"]["description"]
    assert "name no stops" in disruptions and "status is derived" in disruptions


# add-disruption-management: the five staff operations (FEAT-CORE-06) -----------------------------

DISRUPTION_OPERATIONS = {
    "registerDisruption": ("disruptions", "post"),
    "previewDisruption": ("disruptions/preview", "post"),
    "updateDisruption": ("disruptions/{disruption_id}", "patch"),
    "resolveDisruption": ("disruptions/{disruption_id}/resolution", "post"),
    "withdrawDisruption": ("disruptions/{disruption_id}/withdrawal", "post"),
}
# Error codes each operation declares, by status. Preview writes and locks nothing, so it has no
# 409; the operations on one disruption have its 404 (TD-008, TD-009, TD-010).
DISRUPTION_ERRORS = {
    "registerDisruption": {
        "400": ["VALIDATION_ERROR"],
        "409": ["CONCURRENT_CHANGE", "IDEMPOTENCY_CONFLICT"],
        "422": ["INVALID_DISRUPTION_SCOPE"],
    },
    "previewDisruption": {
        "400": ["VALIDATION_ERROR"],
        "422": ["INVALID_DISRUPTION_SCOPE"],
    },
    "updateDisruption": {
        "400": ["VALIDATION_ERROR"],
        "404": ["DISRUPTION_NOT_FOUND"],
        "409": ["CONCURRENT_CHANGE"],
        "422": ["DISRUPTION_CLOSED", "INVALID_DISRUPTION_SCOPE"],
    },
    "resolveDisruption": {
        "400": ["VALIDATION_ERROR"],
        "404": ["DISRUPTION_NOT_FOUND"],
        "409": ["CONCURRENT_CHANGE"],
        "422": ["DISRUPTION_CLOSED"],
    },
    "withdrawDisruption": {
        "400": ["VALIDATION_ERROR"],
        "404": ["DISRUPTION_NOT_FOUND"],
        "409": ["CONCURRENT_CHANGE"],
        "422": ["DISRUPTION_CLOSED"],
    },
}


def test_fr_dis_01_disruption_operations_staff_and_implemented():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, method) in DISRUPTION_OPERATIONS.items():
        operation = admin_operation(document, path, method)
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-06", operation_id
        assert operation["security"] == [{"bearerAuth": ["staff"]}], operation_id
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", operation_id
        assert error_code(document, operation, "403") == "FORBIDDEN", operation_id
        assert error_code(document, operation, "503") == "DEPENDENCY_UNAVAILABLE", operation_id
        for status in ("400", "404", "409", "422"):
            expected = DISRUPTION_ERRORS[operation_id].get(status, [])
            assert sorted(response_codes(document, operation, status)) == expected, (
                operation_id,
                status,
            )

    register = admin_operation(document, *DISRUPTION_OPERATIONS["registerDisruption"])
    (key,) = [contracts.response_object(document, p)[1] for p in register["parameters"]]
    assert (key["name"], key["in"], key["required"]) == ("Idempotency-Key", "header", False)
    for rule in ("scheduled_at", "latest registered wins", "delays add up"):
        assert rule in register["description"], rule


# add-disruption-management: the staff list and read of disruptions (TD-012 to TD-015) -----------

ADMIN_DISRUPTION_READS = {
    "listAdminDisruptions": ("disruptions", {"400": ["VALIDATION_ERROR"], "404": []}),
    "getAdminDisruption": (
        "disruptions/{disruption_id}",
        {"400": ["VALIDATION_ERROR"], "404": ["DISRUPTION_NOT_FOUND"]},
    ),
}
DISRUPTION_SCHEMA = contracts.CONTRACTS / "schemas" / "disruption-v1.schema.json"


def test_fr_dis_02_admin_disruption_reads_staff_only():
    document = contracts.load(contracts.CORE_OPENAPI)
    for operation_id, (path, codes) in ADMIN_DISRUPTION_READS.items():
        operation = admin_operation(document, path, "get")
        assert operation["operationId"] == operation_id
        assert operation["x-implemented"] is True, operation_id
        assert operation["x-feature"] == "FEAT-CORE-06", operation_id
        assert operation["x-consumers"] == ["web"], operation_id
        assert operation["security"] == [{"bearerAuth": ["staff"]}], operation_id
        assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED", operation_id
        assert error_code(document, operation, "403") == "FORBIDDEN", operation_id
        assert error_code(document, operation, "503") == "DEPENDENCY_UNAVAILABLE", operation_id
        # Reads lock and write nothing, and a bad filter is malformed input (TD-015).
        for status in ("409", "422"):
            assert response_codes(document, operation, status) == [], (operation_id, status)
        for status, expected in codes.items():
            assert response_codes(document, operation, status) == expected, (operation_id, status)
    read = admin_operation(document, "disruptions/{disruption_id}", "get")
    assert read["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "../schemas/disruption-v1.schema.json"
    }


def test_fr_his_02_admin_disruption_list_filters_and_page():
    document = contracts.load(contracts.CORE_OPENAPI)
    operation = admin_operation(document, "disruptions", "get")
    parameters = {p["name"]: p for p in operation["parameters"]}
    assert list(parameters) == ["status", "line_id", "stop_id", "from", "until", "cursor", "limit"]
    assert all(p["in"] == "query" and not p.get("required") for p in parameters.values())
    disruption = contracts.load(DISRUPTION_SCHEMA)
    assert parameters["status"]["schema"]["enum"] == disruption["properties"]["status"]["enum"]
    for name in ("from", "until"):
        assert parameters[name]["schema"] == {"type": "string", "format": "date-time"}, name
    assert parameters["limit"]["schema"] == {
        "type": "integer", "minimum": 1, "maximum": 500, "default": 100,
    }

    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/DisruptionPage"}
    page = document["components"]["schemas"]["DisruptionPage"]
    assert page["required"] == ["items", "next_cursor"]
    assert page["properties"]["items"]["items"] == {"$ref": "../schemas/disruption-v1.schema.json"}
    assert page["properties"]["next_cursor"]["type"] == ["string", "null"]
    for rule in ("[from, until)", "counts as the instant starts_at", "status is derived",
                 "name no stops", "starts_at descending"):
        assert rule in operation["description"], rule


# add-history-and-audit: the staff audit read and trips at a stop (TD-007, TD-009, TD-011) --------

AUDIT_ENTRY_SCHEMA = contracts.CONTRACTS / "schemas" / "audit-entry-v1.schema.json"


def test_fr_his_02_audit_read_staff_only_and_paged():
    document = contracts.load(contracts.CORE_OPENAPI)
    operation = admin_operation(document, "audit-entries", "get")
    assert operation["operationId"] == "listAuditEntries"
    assert operation["x-implemented"] is True
    assert operation["x-feature"] == "FEAT-CORE-08"
    assert operation["x-consumers"] == ["web"]
    assert operation["security"] == [{"bearerAuth": ["staff"]}]
    assert sorted(operation["responses"]) == ["200", "400", "401", "403", "503"]
    assert error_code(document, operation, "400") == "VALIDATION_ERROR"
    assert error_code(document, operation, "401") == "AUTHENTICATION_REQUIRED"
    assert error_code(document, operation, "403") == "FORBIDDEN"
    assert error_code(document, operation, "503") == "DEPENDENCY_UNAVAILABLE"

    parameters = {p["name"]: p for p in operation["parameters"]}
    assert list(parameters) == [
        "from", "until", "entity_type", "entity_id", "actor_account_id", "cursor", "limit",
    ]
    assert all(p["in"] == "query" and not p.get("required") for p in parameters.values())
    entry = contracts.load(AUDIT_ENTRY_SCHEMA)
    assert parameters["entity_type"]["schema"]["enum"] == entry["properties"]["entity_type"]["enum"]
    for name in ("from", "until"):
        assert parameters[name]["schema"] == {"type": "string", "format": "date-time"}, name
    assert parameters["limit"]["schema"] == {
        "type": "integer", "minimum": 1, "maximum": 500, "default": 100,
    }
    for rule in ("occurred_at descending", "account id only", "from must be before until"):
        assert rule in operation["description"], rule

    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/AuditEntryPage"}
    page = document["components"]["schemas"]["AuditEntryPage"]
    assert page["required"] == ["items", "next_cursor"]
    assert page["properties"]["items"]["items"] == {"$ref": "../schemas/audit-entry-v1.schema.json"}
    assert page["properties"]["next_cursor"]["type"] == ["string", "null"]

    # TD-002, TD-003, TD-008: eight actions over six entity types, an actor that may be null, and
    # no field that could hold a name or email. account is TD-005 of add-staff-account-creation.
    assert entry["properties"]["entity_type"]["enum"] == [
        "stop", "line", "schedule", "trip", "disruption", "account",
    ]
    assert "Each of the 15 staff writes" in operation["description"]
    assert entry["x-consumers"] == ["web"]
    assert set(entry["required"]) == set(entry["properties"])
    assert len(entry["properties"]["action"]["enum"]) == 8
    assert {"type": "null"} in entry["properties"]["actor_account_id"]["oneOf"]
    assert {example["entity_type"] for example in entry["examples"]} == set(
        entry["properties"]["entity_type"]["enum"]
    )
    assert any(example["actor_account_id"] is None for example in entry["examples"])
    entry_uri = contracts.uri(AUDIT_ENTRY_SCHEMA)
    mismatched = {**entry["examples"][0], "action": "published"}
    assert contracts.errors(entry_uri, mismatched), "a stop is never published"


def test_nfr_sec_06_account_audit_snapshot_has_no_email_or_name():
    entry_uri = contracts.uri(AUDIT_ENTRY_SCHEMA)
    (account,) = [
        example
        for example in contracts.load(AUDIT_ENTRY_SCHEMA)["examples"]
        if example["entity_type"] == "account"
    ]
    assert contracts.errors(entry_uri, account) == []
    assert set(account["snapshot"]) == {"account_id", "role", "created_at"}

    # Entries are never deleted, so personal data in a snapshot could never be erased.
    for field, value in (("email", "rui@example.org"), ("display_name", "Rui")):
        leaking = {**account, "snapshot": {**account["snapshot"], field: value}}
        assert contracts.errors(entry_uri, leaking), field
    missing = {**account, "snapshot": {"account_id": account["entity_id"], "role": "staff"}}
    assert contracts.errors(entry_uri, missing), "created_at is required"
    for action in ("updated", "deactivated"):
        assert contracts.errors(entry_uri, {**account, "action": action}), action


def test_fr_his_02_list_trips_accepts_stop_id():
    document = contracts.load(contracts.CORE_OPENAPI)
    operation = document["paths"]["/api/v1/trips"]["get"]
    assert "security" not in operation
    parameters = {p["name"]: p for p in operation["parameters"]}
    stop = parameters["stop_id"]
    assert stop["in"] == "query" and not stop.get("required")
    assert stop["schema"] == {"$ref": "../schemas/common-v1.schema.json#/$defs/uuid"}
    assert "not served because of a diversion" in operation["description"]
    assert error_code(document, operation, "400") == "VALIDATION_ERROR"


def test_fr_inf_05_list_trips_contract_declares_projected_trips():
    # add-rolling-trip-generation TD-005: opt-in, a separate item schema, the rules in the text.
    document = contracts.load(contracts.CORE_OPENAPI)
    operation = document["paths"]["/api/v1/trips"]["get"]
    parameters = {p["name"]: p for p in operation["parameters"]}
    include = parameters["include_projected"]
    assert include["in"] == "query" and not include.get("required")
    assert include["schema"] == {"type": "boolean", "default": False}
    description = " ".join(operation["description"].split())
    for rule in (
        "include_projected requires service_day_to and cannot be combined with updated_since",
        "400 VALIDATION_ERROR",
        "then the projected trips ordered by service_day, departure from the first stop,"
        " line_id and schedule_trip_id",
        "one limit covers both",
        # The revised rule after the review of PR #168: the window's days not stored yet too.
        "each requested day from today in Lisbon",
        "Within the window these are only the template trips not stored yet",
        "No response lists a template trip and day both as a stored and as a projected trip",
    ):
        assert rule in description, rule

    base = f"{contracts.uri(contracts.CORE_OPENAPI)}#/components/schemas"
    projected = document["components"]["schemas"]["ProjectedTrip"]
    example = projected["example"]
    assert contracts.errors(f"{base}/ProjectedTrip", example) == []
    page = {"items": [example], "next_cursor": None}
    assert contracts.errors(f"{base}/TripPage", page) == []
    # A projected item is never a stored trip, and a stored trip is never a projected one.
    assert contracts.errors(TRIP_SCHEMA, example)
    stored = contracts.load(contracts.CONTRACTS / "schemas" / "trip-v1.schema.json")["examples"][0]
    assert contracts.errors(f"{base}/ProjectedTrip", stored)
    assert contracts.errors(f"{base}/TripPage", {"items": [stored], "next_cursor": None}) == []
    for leaked in ("trip_id", "updated_at"):
        assert contracts.errors(f"{base}/ProjectedTrip", {**example, leaked: stored[leaked]})
    assert contracts.errors(f"{base}/ProjectedTrip", {**example, "status": "withdrawn"})


@pytest.mark.parametrize("component", ["core", "ticketing", "notification"])
def test_nfr_obs_02_metrics_endpoint_documented_in_every_backend_contract(component):
    # add-service-request-metrics TD-007: an internal runtime endpoint, like /health and /version.
    document = contracts.load(contracts.CONTRACTS / "openapi" / f"{component}-v1.yaml")
    operation = document["paths"]["/metrics"]["get"]
    assert operation.get("security", document.get("security", [])) == []
    assert "text/plain" in operation["responses"]["200"]["content"]
    assert "404" in operation["description"]
