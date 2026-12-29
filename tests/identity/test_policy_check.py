"""Tests for the identity policy check — no database required."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from main import app
from src.api.identity_router import get_identity_policy
from src.identity.policy import IdentityPolicy
from src.identity_backfill import policy_check
from src.identity_backfill.entity_set import EntitySet, TrackedEntity, load_entity_set
from src.identity_backfill.policy_check import check_policy, parse_capabilities, read_policy_file
from src.scripts.check_identity_policy import main
from tests.conftest import API_TOKEN

CREATE_ONLY = ("sample_group", "sample", "dataset", "submission")


def _entity(entity_type: str) -> TrackedEntity:
    return TrackedEntity(entity_type, f"tbl_{entity_type}", f"{entity_type}_id", f"{entity_type}_uuid")


SMALL_SET = EntitySet(
    model_name="Test model",
    model_version="1.0.0",
    entities=(_entity("site"), _entity("sample"), _entity("taxa")),
    without_table=("abundance_element_group",),
    untracked=("abundance",),
)

OFF = (False, False)


def _policy_file(path: Path, operations: Mapping[str, tuple[bool, bool]]) -> Path:
    """Writes a policy file with one entry per type. Operations are (bind_existing, allocate_new)."""
    defaults = {
        "entity_subtype": "shared_metadata",
        "accept_uuid": False,
        "auto_confirm": False,
        "operations": {"bind_existing": False, "allocate_new": False},
    }
    entities = {
        entity_type: {"operations": {"bind_existing": bind_existing, "allocate_new": allocate_new}}
        for entity_type, (bind_existing, allocate_new) in operations.items()
    }
    path.write_text(yaml.safe_dump({"entities": entities, "defaults": defaults}), encoding="utf-8")
    return path


def _cutover_operations() -> dict[str, tuple[bool, bool]]:
    """Returns the operations decided for the cutover, for every tracked type in the entity set."""
    return {entity.entity_type: (entity.entity_type not in CREATE_ONLY, True) for entity in load_entity_set().entities}


def _found(path: Path, *, cutover_operations: bool = False) -> list[tuple[str, str]]:
    findings = check_policy(read_policy_file(path), SMALL_SET, cutover_operations=cutover_operations)
    return [(finding.code, finding.subject) for finding in findings]


class TestFindings:
    def test_a_complete_file_has_no_findings(self, tmp_path: Path) -> None:
        """A tracked type without a table needs no entry, and a child type may be listed with everything off."""
        path = _policy_file(tmp_path / "policy.yml", {"site": OFF, "sample": OFF, "taxa": OFF, "abundance": OFF})

        assert _found(path) == []

    def test_a_type_without_a_table_may_have_an_entry(self, tmp_path: Path) -> None:
        operations = {"site": OFF, "sample": OFF, "taxa": OFF, "abundance_element_group": OFF}

        assert _found(_policy_file(tmp_path / "policy.yml", operations)) == []

    def test_name_that_is_not_a_target_model_entity(self, tmp_path: Path) -> None:
        operations = {"site": OFF, "sample": OFF, "taxa": OFF, "taxa_tree_master": OFF}

        assert _found(_policy_file(tmp_path / "policy.yml", operations)) == [("unknown_entity_type", "taxa_tree_master")]

    def test_tracked_type_without_an_entry(self, tmp_path: Path) -> None:
        path = _policy_file(tmp_path / "policy.yml", {"site": OFF, "sample": OFF})

        assert _found(path) == [("missing_policy_entry", "taxa")]

    @pytest.mark.parametrize(("operations", "enabled"), [((True, False), "bind_existing"), ((False, True), "allocate_new")])
    def test_child_type_with_an_operation_on(self, tmp_path: Path, operations: tuple[bool, bool], enabled: str) -> None:
        path = _policy_file(tmp_path / "policy.yml", {"site": OFF, "sample": OFF, "taxa": OFF, "abundance": operations})

        findings = check_policy(read_policy_file(path), SMALL_SET)

        assert [(finding.code, finding.subject, finding.detail) for finding in findings] == [
            ("untracked_operation_enabled", "abundance", enabled)
        ]

    @pytest.mark.parametrize(
        ("entity_type", "operations"),
        [("site", (True, False)), ("site", (False, True)), ("sample", (True, True)), ("sample", (False, False))],
    )
    def test_operations_that_differ_from_the_cutover_decision(
        self, tmp_path: Path, entity_type: str, operations: tuple[bool, bool]
    ) -> None:
        decided = {"site": (True, True), "sample": (False, True), "taxa": (True, True)}
        path = _policy_file(tmp_path / "policy.yml", {**decided, entity_type: operations})

        assert _found(path, cutover_operations=True) == [("operations_differ", entity_type)]
        assert _found(path) == []

    def test_a_missing_entry_is_reported_once_with_cutover_operations(self, tmp_path: Path) -> None:
        path = _policy_file(tmp_path / "policy.yml", {"site": (True, True), "sample": (False, True)})

        assert _found(path, cutover_operations=True) == [("missing_policy_entry", "taxa")]


class TestCommand:
    def test_repository_file_passes(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main([]) == 0
        assert "No findings" in capsys.readouterr().out

    def test_repository_file_is_used_even_when_another_file_is_configured(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("IDENTITY_POLICY_FILE", str(_policy_file(tmp_path / "policy.yml", {})))

        assert main([]) == 0

    def test_findings_give_exit_status_1(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        path = _policy_file(tmp_path / "policy.yml", {**_cutover_operations(), "abundance": (True, False)})

        assert main(["--policy-file", str(path)]) == 1
        assert "untracked_operation_enabled: abundance (bind_existing)" in capsys.readouterr().out

    def test_repository_file_passes_with_cutover_operations(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["--cutover-operations"]) == 0
        assert "No findings" in capsys.readouterr().out

    def test_file_with_the_decided_operations_passes(self, tmp_path: Path) -> None:
        path = _policy_file(tmp_path / "policy.yml", _cutover_operations())

        assert main(["--policy-file", str(path), "--cutover-operations"]) == 0

    def test_unreadable_file_gives_exit_status_2(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["--policy-file", str(tmp_path / "absent.yml")]) == 2
        assert "Could not run" in capsys.readouterr().err

    def test_unreachable_service_gives_exit_status_2(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["--url", "http://127.0.0.1:1"]) == 2
        assert "Could not run" in capsys.readouterr().err

    def test_file_and_url_cannot_both_be_given(self) -> None:
        with pytest.raises(SystemExit) as raised:
            main(["--policy-file", "policy.yml", "--url", "http://127.0.0.1:1"])

        assert raised.value.code == 2


@pytest.fixture(name="serve_policy")
def _serve_policy(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], list[str]]:
    """Answers the check's HTTP requests with the service's own endpoint, using the given policy file.

    Returns the list of requested URLs, which fills as requests are made.
    """

    def serve(path: Path) -> list[str]:
        monkeypatch.setitem(app.dependency_overrides, get_identity_policy, lambda: IdentityPolicy(policy_path=path))
        client = TestClient(app)
        urls: list[str] = []

        def get(url: str, *, headers: dict[str, str], **_kwargs: object):
            urls.append(url)
            return client.get(url.removeprefix("http://authority.test"), headers=headers)

        monkeypatch.setattr(policy_check.httpx, "get", get)
        return urls

    return serve


@pytest.fixture(name="token_file")
def _token_file(tmp_path: Path) -> Path:
    """Writes the token that the `api_caller` fixture accepts to a file that only its owner can read."""
    path = tmp_path / "token"
    path.write_text(f"{API_TOKEN}\n", encoding="utf-8")
    path.chmod(0o600)
    return path


@pytest.mark.usefixtures("api_caller")
class TestRunningService:
    def test_capabilities_give_the_same_findings_as_the_file(
        self, tmp_path: Path, token_file: Path, serve_policy: Callable[[Path], list[str]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        operations = {**_cutover_operations(), "abundance": (False, True), "taxa_tree_master": OFF, "site": OFF}
        del operations["location"]
        path = _policy_file(tmp_path / "policy.yml", operations)

        assert main(["--policy-file", str(path), "--cutover-operations"]) == 1
        from_file = capsys.readouterr().out.splitlines()[1:]
        urls = serve_policy(path)
        assert main(["--url", "http://authority.test/", "--token-file", str(token_file), "--cutover-operations"]) == 1
        from_service = capsys.readouterr().out.splitlines()[1:]

        assert urls == ["http://authority.test/identity/capabilities"]
        assert from_service == from_file
        assert len(from_file) == 5  # four findings and the count

    def test_http_error_gives_exit_status_2(self, serve_policy: Callable[[Path], list[str]], tmp_path: Path, token_file: Path) -> None:
        serve_policy(_policy_file(tmp_path / "policy.yml", {}))

        assert main(["--url", "http://authority.test/wrong-prefix", "--token-file", str(token_file)]) == 2

    def test_without_a_token_file_no_token_is_sent(
        self, serve_policy: Callable[[Path], list[str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        serve_policy(_policy_file(tmp_path / "policy.yml", _cutover_operations()))

        assert main(["--url", "http://authority.test"]) == 2
        error = capsys.readouterr().err
        assert "401" in error
        assert "--token-file" in error

    def test_parse_capabilities_ignores_fields_it_does_not_use(self) -> None:
        payload = {"entities": [{"entity_type": "site", "bind_existing": True, "allocate_new": False, "added_later": 1}]}

        assert parse_capabilities(payload) == {"site": policy_check.Operations(True, False)}


class TestToken:
    def test_proxies_and_redirects_are_not_used(self, monkeypatch: pytest.MonkeyPatch, token_file: Path) -> None:
        """Either could send the token to another host."""
        sent: list[dict[str, object]] = []

        def get(url: str, **kwargs: object) -> httpx.Response:
            sent.append(kwargs)
            return httpx.Response(302, headers={"Location": "http://elsewhere.test/"}, request=httpx.Request("GET", url))

        monkeypatch.setattr(policy_check.httpx, "get", get)

        assert main(["--url", "http://authority.test", "--token-file", str(token_file)]) == 2
        assert len(sent) == 1
        assert sent[0]["headers"] == {"Authorization": f"Bearer {API_TOKEN}"}
        assert sent[0]["follow_redirects"] is False
        assert sent[0]["trust_env"] is False

    @pytest.mark.parametrize(
        ("content", "mode", "message"),
        [
            (b"s3cret\n", 0o644, "chmod 600"),
            (b"", 0o600, "one line"),
            (b"s3cret\nsecond\n", 0o600, "one line"),
            (b"s3cret word\n", 0o600, "valid token"),
            ("s3cret\u00e5\n".encode(), 0o600, "valid token"),
        ],
    )
    def test_unusable_token_file_stops_the_check_before_the_request(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], content: bytes, mode: int, message: str
    ) -> None:
        monkeypatch.setattr(policy_check.httpx, "get", lambda *_args, **_kwargs: pytest.fail("a request was sent"))
        path = tmp_path / "token"
        path.write_bytes(content)
        path.chmod(mode)

        assert main(["--url", "http://authority.test", "--token-file", str(path)]) == 2
        output = capsys.readouterr()
        assert message in output.err
        assert "s3cret" not in output.out + output.err

    def test_missing_token_file_gives_exit_status_2(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["--url", "http://authority.test", "--token-file", str(tmp_path / "absent")]) == 2
        assert "absent" in capsys.readouterr().err

    def test_token_file_without_url_is_refused(self, token_file: Path) -> None:
        with pytest.raises(SystemExit) as raised:
            main(["--token-file", str(token_file)])

        assert raised.value.code == 2
