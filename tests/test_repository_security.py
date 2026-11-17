from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_pull_request_ci_uses_read_only_repository_permissions():
    workflow = (ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(
        encoding="utf-8"
    )

    assert "pull_request_target" not in workflow
    assert "permissions:\n  contents: read" in workflow
    assert "permissions:\n      contents: read" in workflow


def test_codeowners_covers_repository_security_files():
    codeowners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")

    assert "/.github/workflows/ @RodrigoRLuis" in codeowners
    assert "/.github/CODEOWNERS @RodrigoRLuis" in codeowners
    assert "/.github/pull_request_template.md @RodrigoRLuis" in codeowners
