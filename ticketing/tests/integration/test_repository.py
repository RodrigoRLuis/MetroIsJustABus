from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from ticketing.domain.ticket_types import (
    Definition,
    KeyConflict,
    NameConflict,
    NotFound,
    VersionConflict,
)

pytestmark = pytest.mark.integration


def create(repository, payload, instant, key="create", scope="verified-test-staff"):
    return repository.create(Definition.from_payload(payload), scope, key, instant)[0]


def parallel(function):
    barrier = Barrier(2)

    def run(index):
        barrier.wait(timeout=5)
        try:
            return function(index)
        except (NameConflict, VersionConflict) as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as executor:
        return list(executor.map(run, range(2)))


def test_fr_tkt_01_create_and_replace_repository(repository, definition_payload, instant):
    body = create(repository, definition_payload, instant)
    assert repository.get(body["id"]) == body
    definition = Definition.from_payload(
        {**definition_payload, "name": "Revised", "is_active": False}
    )
    replacement = repository.replace(body["id"], 1, definition, instant)
    assert replacement["version"] == 2
    assert replacement["revision_id"] != body["revision_id"]
    with pytest.raises(NotFound):
        repository.get(body["id"])
    assert repository.get(body["id"], public=False) == replacement
    restored = repository.replace(body["id"], 2, replace(definition, is_active=True), instant)
    assert repository.get(body["id"]) == restored


def test_fr_tkt_01_postgres_definition_constraints(repository, definition_payload, instant):
    body = create(repository, definition_payload, instant)
    invalid = [
        ("amount", -1),
        ("currency", "eur"),
        ("validity_duration_seconds", 0),
        ("permitted_journeys", 0),
        ("name", ""),
        ("conditions_of_use", ""),
    ]
    for field, value in invalid:
        definition = replace(Definition.from_payload(definition_payload), **{field: value})
        with pytest.raises(psycopg.errors.CheckViolation):
            repository.replace(body["id"], 1, definition, instant)
    assert repository.get(body["id"]) == body


def test_fr_tkt_01_duplicate_normalized_name_including_inactive(
    repository, definition_payload, instant
):
    create(repository, {**definition_payload, "is_active": False}, instant)
    with pytest.raises(NameConflict):
        create(repository, {**definition_payload, "name": "  DAY TICKET "}, instant, "another")


def test_fr_tkt_01_concurrent_duplicate_name(repository, definition_payload, instant):
    outcomes = parallel(lambda index: create(repository, definition_payload, instant, str(index)))
    assert sum(isinstance(value, dict) for value in outcomes) == 1
    assert sum(isinstance(value, NameConflict) for value in outcomes) == 1


def test_fr_tkt_01_concurrent_replacement_one_winner(repository, definition_payload, instant):
    body = create(repository, definition_payload, instant)
    definition = Definition.from_payload(definition_payload)
    outcomes = parallel(
        lambda index: repository.replace(body["id"], 1, replace(definition, amount=index), instant)
    )
    assert sum(isinstance(value, dict) for value in outcomes) == 1
    assert sum(isinstance(value, VersionConflict) for value in outcomes) == 1
    with repository.connection() as connection:
        assert (
            connection.execute("SELECT count(*) AS n FROM ticket_type_revisions").fetchone()["n"]
            == 2
        )


def test_fr_tkt_01_failed_mutation_rolls_back(repository, definition_payload, instant):
    original = create(repository, definition_payload, instant)
    create(repository, {**definition_payload, "name": "Reserved"}, instant, "other")
    with pytest.raises(NameConflict):
        repository.replace(
            original["id"],
            1,
            Definition.from_payload({**definition_payload, "name": "Reserved"}),
            instant,
        )
    assert repository.get(original["id"]) == original
    with repository.connection() as connection:
        assert (
            connection.execute("SELECT count(*) AS n FROM ticket_type_revisions").fetchone()["n"]
            == 2
        )


def test_fr_tkt_02_consistent_page_and_count(repository, definition_payload, instant):
    for index in range(3):
        create(
            repository,
            {**definition_payload, "name": str(index), "is_active": index != 2},
            instant,
            str(index),
        )
    page = repository.list(1, 1)
    assert len(page["items"]) == 1 and page["total"] == 2
    assert repository.list(20, 0, public=False)["total"] == 3
    assert repository.list(20, 0, public=False, is_active=False)["total"] == 1
    assert repository.list(20, 100)["items"] == []


def test_fr_tkt_09_pinned_revision_unchanged(repository, definition_payload, instant):
    original = create(repository, definition_payload, instant)
    with repository.connection() as connection:
        before = connection.execute(
            "SELECT * FROM ticket_type_revisions WHERE id=%s", (original["revision_id"],)
        ).fetchone()
    repository.replace(
        original["id"],
        1,
        Definition.from_payload(
            {
                **definition_payload,
                "name": "New",
                "price": {"amount": 900, "currency": "USD"},
                "conditions_of_use": "Changed",
                "validity_duration_seconds": 60,
                "permitted_journeys": 1,
                "is_active": False,
            }
        ),
        instant,
    )
    with repository.connection() as connection:
        after = connection.execute(
            "SELECT * FROM ticket_type_revisions WHERE id=%s", (original["revision_id"],)
        ).fetchone()
    assert before == after


@pytest.mark.parametrize(
    "operation", ["UPDATE ticket_type_revisions SET amount=1", "DELETE FROM ticket_type_revisions"]
)
def test_fr_tkt_09_revision_update_and_delete_rejected(
    repository, definition_payload, instant, operation
):
    create(repository, definition_payload, instant)
    with pytest.raises(psycopg.errors.CheckViolation):
        with repository.connection() as connection:
            connection.execute(operation)


def test_fr_tkt_01_identity_name_matches_current_revision(repository, definition_payload, instant):
    original = create(repository, definition_payload, instant)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with repository.connection() as connection:
            connection.execute(
                "UPDATE ticket_types SET name=%s WHERE id=%s", ("Drift", original["id"])
            )


def test_fr_tkt_01_creation_retry_after_lost_response(repository, definition_payload, instant):
    original = create(repository, definition_payload, instant)
    assert create(repository, definition_payload, instant) == original
    assert repository.list(20, 0)["total"] == 1


def test_fr_tkt_01_concurrent_creation_same_key(repository, definition_payload, instant):
    results = parallel(lambda _: create(repository, definition_payload, instant))
    assert results[0] == results[1]
    assert repository.list(20, 0)["total"] == 1


def test_fr_tkt_01_creation_key_payload_conflict(repository, definition_payload, instant):
    create(repository, definition_payload, instant)
    with pytest.raises(KeyConflict):
        create(repository, {**definition_payload, "permitted_journeys": 1}, instant)


def test_fr_tkt_01_creation_key_principal_isolation(repository, definition_payload, instant):
    first = create(repository, definition_payload, instant)
    other = create(
        repository, {**definition_payload, "name": "Other"}, instant, scope="another-verified-staff"
    )
    assert first["id"] != other["id"]


def test_fr_tkt_01_retry_replays_original_after_edit(repository, definition_payload, instant):
    original = create(repository, definition_payload, instant)
    repository.replace(
        original["id"],
        1,
        Definition.from_payload({**definition_payload, "is_active": False}),
        instant,
    )
    assert create(repository, definition_payload, instant) == original


def test_fr_tkt_01_failed_creation_does_not_reserve_key(repository, definition_payload, instant):
    create(repository, definition_payload, instant)
    with pytest.raises(NameConflict):
        create(repository, definition_payload, instant, "failed")
    result = create(repository, {**definition_payload, "name": "Recovered"}, instant, "failed")
    assert result["version"] == 1


def test_fr_tkt_01_missing_resources(repository, definition_payload, instant):
    with pytest.raises(NotFound):
        repository.get(str(uuid4()))
    with pytest.raises(NotFound):
        repository.replace(str(uuid4()), 1, Definition.from_payload(definition_payload), instant)
