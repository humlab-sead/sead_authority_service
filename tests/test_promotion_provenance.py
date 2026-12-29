"""Tests for scripts/ci/verify_promotion_provenance.sh with more than one base.

promote.sh passes main as a second base for a dev to staging promotion. A commit reachable from any
base is not part of the promotion.
"""

import os
import subprocess
from pathlib import Path

import pytest

VERIFIER: Path = Path(__file__).resolve().parents[1] / "scripts/ci/verify_promotion_provenance.sh"
DIRECT_SUBJECT = "fix: change code directly on staging"


def _git(repository: Path, *arguments: str) -> None:
    command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *arguments]
    subprocess.run(command, cwd=repository, check=True, capture_output=True)


def _commit(repository: Path, message: str, name: str) -> None:
    (repository / name).parent.mkdir(parents=True, exist_ok=True)
    (repository / name).write_text(f"{message}\n", encoding="utf-8")
    _git(repository, "add", name)
    _git(repository, "commit", "--quiet", "-m", message)


@pytest.fixture(name="repository")
def repository_fixture(tmp_path: Path) -> Path:
    """Build a repository where `staging` holds a code commit that has no pull request and is not on `main`."""
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "--quiet", "--initial-branch", "main")
    _commit(repository, "docs: initial", "docs/README.md")
    _git(repository, "checkout", "--quiet", "-b", "staging")
    _commit(repository, DIRECT_SUBJECT, "src/app.py")
    _git(repository, "checkout", "--quiet", "-b", "dev")
    _commit(repository, "docs: add proposal", "docs/proposal.md")
    return repository


def _verify(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the check with a stand-in `gh` that reports no pull request for any commit."""
    stub = repository.parent / "bin/gh"
    stub.parent.mkdir(exist_ok=True)
    stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    stub.chmod(0o755)
    environment = {name: value for name, value in os.environ.items() if name not in {"GITHUB_STEP_SUMMARY", "PROTECTED_PATHS"}}
    # A developer BASH_ENV file can rewrite PATH and hide the stand-in.
    environment |= {"BASH_ENV": "", "GITHUB_REPOSITORY": "example-org/example-repo"}
    environment["PATH"] = f"{stub.parent}{os.pathsep}{environment['PATH']}"
    command = ["bash", str(VERIFIER), *arguments]
    return subprocess.run(command, cwd=repository, env=environment, capture_output=True, text=True, check=False)


def test_commit_reachable_from_any_base_is_not_checked(repository: Path) -> None:
    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 0, result.stdout + result.stderr


def test_commit_outside_every_base_is_reported(repository: Path) -> None:
    result = _verify(repository, "--base", "main", "--head", "dev")

    assert result.returncode == 1
    assert DIRECT_SUBJECT in result.stdout
