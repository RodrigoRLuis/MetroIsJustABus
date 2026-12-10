"""`make dev-keys` (infra/dev_keys.py): local secrets are generated, never committed.

ADR-008, ADR-015.

Requirements: NFR-SEC-02, NFR-DEP-05.
"""

import re

import pytest

from infra import dev_keys
from infra.dev_keys import BROKER_PASSWORDS, EXAMPLE, current_values, write_keys


def values(path) -> dict[str, str]:
    return current_values(path.read_text(encoding="utf-8").splitlines())


def test_nfr_sec_02_dev_keys_fill_only_placeholder_broker_passwords(tmp_path, capsys):
    """secure-broker-access TD-007: missing, empty or placeholder broker passwords are filled; a
    value already set is kept, so rotating the key pair never changes the broker's passwords."""
    target = tmp_path / ".env"
    target.write_text(
        "RABBITMQ_PASSWORD=kept-admin-password\n"
        "RABBITMQ_CORE_PASSWORD=replace-with-broker-core-password\n"
        "RABBITMQ_TICKETING_PASSWORD=\n"
        "RABBITMQ_NOTIFICATION_PASSWORD=kept-notification-password\n"
        "JWT_PRIVATE_KEY=old\n",
        encoding="utf-8",
    )

    write_keys(target)

    written = values(target)
    assert written["RABBITMQ_PASSWORD"] == "kept-admin-password"
    assert written["RABBITMQ_NOTIFICATION_PASSWORD"] == "kept-notification-password"
    filled = (
        "RABBITMQ_CORE_PASSWORD",
        "RABBITMQ_TICKETING_PASSWORD",
        "RABBITMQ_DLQ_REPLAY_PASSWORD",
    )
    for name in filled:
        # Passes the broker's checks: at least 16 characters, safe in a URL unescaped.
        assert re.fullmatch(r"[0-9a-f]{32}", written[name]), name
    assert len({written[name] for name in filled}) == 3
    assert written["JWT_PRIVATE_KEY"] != "old"
    output = capsys.readouterr().out
    assert all(written[name] not in output for name in filled)

    # A second run, to rotate the key pair, leaves every broker password as it is.
    write_keys(target)
    assert {name: values(target)[name] for name in BROKER_PASSWORDS} == {
        name: written[name] for name in BROKER_PASSWORDS
    }


def test_nfr_sec_02_dev_keys_new_env_has_no_placeholder_broker_password(tmp_path, monkeypatch):
    target = tmp_path / ".env"
    monkeypatch.setattr(dev_keys, "EXAMPLE", EXAMPLE)

    write_keys(target)

    written = values(target)
    for name in BROKER_PASSWORDS:
        assert not written[name].startswith("replace-with-"), name


def test_nfr_sec_02_dev_keys_refuse_the_committed_example():
    with pytest.raises(SystemExit):
        write_keys(EXAMPLE)
