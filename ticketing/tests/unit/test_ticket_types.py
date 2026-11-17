from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

from ticketing.domain.ticket_types import (
    MAX_INTEGER,
    Definition,
    InvalidRequest,
    NotFound,
    TicketTypeError,
    VersionConflict,
    utc_timestamp,
)
from ticketing.services.ticket_types import TicketTypeService


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "x" * 120),
        ("conditions_of_use", "x" * 4000),
        ("permitted_journeys", MAX_INTEGER),
        ("validity_duration_seconds", MAX_INTEGER),
        ("price", {"amount": 0, "currency": "EUR"}),
        ("price", {"amount": MAX_INTEGER, "currency": "USD"}),
        ("is_active", False),
        ("name", "  Ticket  "),
    ],
)
def test_fr_tkt_01_valid_definition_boundaries(definition_payload, field, value):
    definition_payload[field] = value
    result = Definition.from_payload(definition_payload)
    assert result.payload()[field] == (value.strip() if isinstance(value, str) else value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", ""),
        ("name", " \t "),
        ("name", "x" * 121),
        ("name", "bad\x00name"),
        ("conditions_of_use", ""),
        ("conditions_of_use", "x" * 4001),
        ("permitted_journeys", 0),
        ("permitted_journeys", MAX_INTEGER + 1),
        ("validity_duration_seconds", 0),
        ("validity_duration_seconds", -1),
        ("price", {"amount": -1, "currency": "EUR"}),
        ("price", {"amount": MAX_INTEGER + 1, "currency": "EUR"}),
        ("price", {"amount": 1, "currency": "eur"}),
        ("price", {"amount": 1, "currency": "ÉUR"}),
    ],
)
def test_fr_tkt_01_rejects_invalid_terms(definition_payload, field, value):
    definition_payload[field] = value
    with pytest.raises(TicketTypeError) as error:
        Definition.from_payload(definition_payload)
    assert error.value.code == "INVALID_TICKET_TYPE"


@pytest.mark.parametrize(
    "mutation",
    [
        {"permitted_journeys": True},
        {"validity_duration_seconds": 1.0},
        {"price": {"amount": True, "currency": "EUR"}},
        {"price": {"amount": 1.6, "currency": "EUR"}},
        {"price": {"amount": 1}},
        {"is_active": "true"},
        {"name": None},
        {"unknown": "x"},
    ],
)
def test_fr_tkt_01_structural_validation(definition_payload, mutation):
    with pytest.raises(InvalidRequest):
        Definition.from_payload({**definition_payload, **mutation})


def test_fr_tkt_01_missing_fields_and_nonobjects(definition_payload):
    for invalid in (None, [], "text", {}, {"name": "only"}):
        with pytest.raises(InvalidRequest):
            Definition.from_payload(invalid)
    for field in definition_payload:
        invalid = deepcopy(definition_payload)
        del invalid[field]
        with pytest.raises(InvalidRequest):
            Definition.from_payload(invalid)


def test_fr_tkt_01_replace_deactivate_reactivate(definition_payload, instant):
    repository = Mock()
    service = TicketTypeService(repository, clock=lambda: instant)
    type_id = str(uuid4())
    for version, active in enumerate((False, True), 1):
        payload = {**definition_payload, "is_active": active, "expected_version": version}
        service.replace(type_id, payload)
        repository.replace.assert_called_with(
            type_id,
            version,
            Definition.from_payload({**definition_payload, "is_active": active}),
            instant,
        )
    repository.create.assert_not_called()


def test_fr_tkt_01_stale_expected_version(definition_payload, instant):
    repository = Mock()
    repository.replace.side_effect = VersionConflict()
    service = TicketTypeService(repository, clock=lambda: instant)
    with pytest.raises(VersionConflict):
        service.replace(str(uuid4()), {**definition_payload, "expected_version": 1})
    assert repository.replace.call_count == 1


def test_fr_tkt_02_only_current_active_types():
    repository = Mock()
    service = TicketTypeService(repository)
    service.list()
    repository.list.assert_called_once_with(20, 0, public=True, is_active=None)
    repository.get.side_effect = NotFound()
    type_id = str(uuid4())
    with pytest.raises(NotFound):
        service.get(type_id)
    repository.get.assert_called_once_with(type_id, public=True)
    with pytest.raises(InvalidRequest):
        service.list(is_active=False)


@pytest.mark.parametrize("limit,offset", [(0, 0), (101, 0), (True, 0), (20, -1), (20, 1.0)])
def test_fr_tkt_02_invalid_pagination(limit, offset):
    repository = Mock()
    with pytest.raises(InvalidRequest):
        TicketTypeService(repository).list(limit, offset)
    repository.list.assert_not_called()


@pytest.mark.parametrize("key", ["", "x" * 129, "contains space", "\n", "é", None])
def test_fr_tkt_01_invalid_creation_key(definition_payload, key):
    repository = Mock()
    with pytest.raises(InvalidRequest):
        TicketTypeService(repository).create(definition_payload, "verified-test-principal", key)
    repository.create.assert_not_called()


@pytest.mark.parametrize(
    "instant",
    [
        datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc),
        datetime(2026, 3, 29, 1, 1, tzinfo=timezone.utc),
        datetime(2026, 10, 25, 0, 59, tzinfo=timezone.utc),
        datetime(2026, 10, 25, 1, 1, tzinfo=timezone.utc),
    ],
)
def test_fr_tkt_01_duration_across_lisbon_dst(definition_payload, instant):
    repository = Mock()
    TicketTypeService(repository, lambda: instant).create(definition_payload, "staff-test", "key")
    args = repository.create.call_args.args
    assert args[0].validity_duration_seconds == 86400
    assert utc_timestamp(args[3]).endswith("Z")


def test_fr_tkt_02_duration_across_midnight_and_late_trip(definition_payload):
    for instant in (
        datetime(2026, 11, 17, 23, 59, tzinfo=timezone.utc),
        datetime(2026, 11, 18, 0, 35, tzinfo=timezone.utc),
    ):
        repository = Mock()
        TicketTypeService(repository, lambda: instant).create(
            definition_payload, "staff-test", "key"
        )
        assert repository.create.call_args.args[0].validity_duration_seconds == 86400
        assert len(repository.method_calls) == 1


def test_nfr_dat_03_naive_clock_rejected():
    with pytest.raises(ValueError):
        utc_timestamp(datetime(2026, 11, 17))
