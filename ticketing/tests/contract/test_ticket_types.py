from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft4Validator, FormatChecker, ValidationError
from openapi_spec_validator import validate
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT4

DOCUMENT = yaml.safe_load(Path("contracts/openapi/ticketing-v1.yaml").read_text())
REGISTRY = Registry().with_resource(
    "urn:ticketing", Resource.from_contents(DOCUMENT, default_specification=DRAFT4)
)


def validate_payload(schema_name, payload):
    Draft4Validator(
        {"$ref": f"urn:ticketing#/components/schemas/{schema_name}"},
        registry=REGISTRY,
        format_checker=FormatChecker(),
    ).validate(payload)


def assert_response(path, method, response):
    operation = DOCUMENT["paths"][path][method]
    specification = operation["responses"][str(response.status_code)]
    if "$ref" in specification:
        specification = DOCUMENT["components"]["responses"][specification["$ref"].split("/")[-1]]
    schema = specification["content"]["application/json"]["schema"]
    Draft4Validator(
        {"$ref": "urn:ticketing" + schema["$ref"]},
        registry=REGISTRY,
        format_checker=FormatChecker(),
    ).validate(response.json)
    assert response.headers["X-Correlation-Id"]
    for name, header in specification.get("headers", {}).items():
        if "$ref" in header or header.get("required"):
            assert name in response.headers


def test_nfr_com_03_ticket_types_openapi_valid():
    validate(DOCUMENT)


def test_fr_tkt_01_admin_operations_require_bearer():
    operations = 0
    for path, methods in DOCUMENT["paths"].items():
        if "/admin/" in path:
            for method in ("get", "post", "put"):
                if method in methods:
                    operations += 1
                    assert methods[method]["security"] == [{"bearerAuth": []}]
                    assert {"401", "403"}.issubset(methods[method]["responses"])
    assert operations == 4


def test_fr_tkt_02_public_operations_have_no_security():
    for path in ("/api/v1/ticket-types", "/api/v1/ticket-types/{ticket_type_id}"):
        assert DOCUMENT["paths"][path]["get"]["security"] == []


def test_nfr_tst_04_ticket_types_contract_examples():
    for name in ("TicketType",):
        validate_payload(name, DOCUMENT["components"]["schemas"][name]["example"])
    example = DOCUMENT["paths"]["/api/v1/admin/ticket-types"]["post"]["requestBody"]["content"][
        "application/json"
    ]["example"]
    validate_payload("Definition", example)
    validate_payload("Replacement", {**example, "expected_version": 1})
    for response in DOCUMENT["components"]["responses"].values():
        content = response.get("content", {}).get("application/json", {})
        if "example" in content:
            validate_payload("Error", content["example"])


def test_nfr_tst_04_contract_detects_incompatible_response():
    example = deepcopy(DOCUMENT["components"]["schemas"]["TicketType"]["example"])
    del example["revision_id"]
    with pytest.raises(ValidationError):
        validate_payload("TicketType", example)


@pytest.mark.parametrize(
    "mutation",
    [
        {"unknown": True},
        {"price": {"amount": 1.6, "currency": "EUR"}},
        {"price": {"amount": True, "currency": "EUR"}},
        {"permitted_journeys": 0},
        {"validity_duration_seconds": -1},
        {"is_active": "true"},
    ],
)
def test_nfr_tst_04_contract_rejects_incompatible_request(mutation):
    example = deepcopy(DOCUMENT["components"]["schemas"]["TicketType"]["example"])
    example = {
        k: v
        for k, v in example.items()
        if k in DOCUMENT["components"]["schemas"]["Definition"]["properties"]
    }
    with pytest.raises(ValidationError):
        validate_payload("Definition", {**example, **mutation})
