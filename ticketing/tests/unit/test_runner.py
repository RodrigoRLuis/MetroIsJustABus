import io
import subprocess
import tarfile
from unittest.mock import Mock

import pytest

from ticketing.tests import run
from ticketing.tests.run import require_dependencies


def test_nfr_tst_02_full_suite_requires_real_postgres():
    with pytest.raises(ValueError, match="Real PostgreSQL"):
        require_dependencies(None, "http://127.0.0.1:1")


def test_nfr_tst_03_full_suite_requires_deployed_service():
    with pytest.raises(ValueError, match="deployed HTTP"):
        require_dependencies("postgresql://unused", None)


@pytest.mark.parametrize("previous_ref", ["HEAD^", "refs/remotes/origin/main", "a" * 40])
def test_nfr_dep_08_rollback_uses_selected_source_reference(tmp_path, monkeypatch, previous_ref):
    commands = []
    commit = "b" * 40

    def execute(arguments, **kwargs):
        commands.append(arguments)
        if arguments[:2] == ["git", "archive"]:
            archive = next(arg.split("=", 1)[1] for arg in arguments if arg.startswith("--output="))
            with tarfile.open(archive, "w") as bundle:
                contents = b"previous release source"
                member = tarfile.TarInfo("ticketing/app.py")
                member.size = len(contents)
                bundle.addfile(member, io.BytesIO(contents))
        return subprocess.CompletedProcess(arguments, 0, stdout=commit + "\n")

    monkeypatch.setattr(run, "execute", execute)
    tag, recorded_commit = run.build_previous_image("rollback-test", tmp_path, previous_ref)

    archive_command = next(command for command in commands if command[:2] == ["git", "archive"])
    assert archive_command[-3:] == [previous_ref, "shared", "ticketing"]
    assert ["git", "rev-parse", previous_ref] in commands
    assert (
        tmp_path / "previous-source/ticketing/app.py"
    ).read_bytes() == b"previous release source"
    assert tag == "rollback-test-previous:local"
    assert recorded_commit == commit


def test_nfr_dep_08_cli_forwards_explicit_previous_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "ROOT", tmp_path)
    baseline = Mock(side_effect=OSError("Stop before container work"))
    monkeypatch.setattr(run, "build_previous_image", baseline)
    monkeypatch.setattr(run.subprocess, "run", Mock(return_value=Mock(stdout="", stderr="")))

    assert run.main(["--independent", "--previous-ref", "selected-base"]) == 1
    assert baseline.call_args.args[2] == "selected-base"
