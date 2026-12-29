"""Tests for scripts/sims_operator.py, run against a local HTTP stub."""

from __future__ import annotations

import json
import socket
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

MODULE_SPEC = spec_from_file_location(
    "sims_operator",
    Path(__file__).resolve().parents[1] / "scripts" / "sims_operator.py",
)
if MODULE_SPEC is None or MODULE_SPEC.loader is None:
    raise RuntimeError("Could not load sims_operator.py")
sims_operator = module_from_spec(MODULE_SPEC)
sys.modules["sims_operator"] = sims_operator
MODULE_SPEC.loader.exec_module(sims_operator)

BINDING_SET_UUID = "6f1f3c0e-3f0b-4c39-9f43-0d4b2a5f7c11"
TOKEN = "recognizable-operator-token"


class StubServer(HTTPServer):
    """Records each request and answers all of them with the configured response."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.requests: list[tuple[str, str]] = []
        self.authorizations: list[str | None] = []
        self.status = 200
        self.body = b"{}"
        self.location: str | None = None


class StubHandler(BaseHTTPRequestHandler):
    """Answers any method with the status and body set on the server."""

    server: StubServer

    def _answer(self) -> None:
        self.server.requests.append((self.command, self.path))
        self.server.authorizations.append(self.headers.get("Authorization"))
        self.send_response(self.server.status)
        if self.server.location is not None:
            self.send_header("Location", self.server.location)
        self.send_header("Content-Length", str(len(self.server.body)))
        self.end_headers()
        self.wfile.write(self.server.body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _answer

    def log_message(self, format: str, *args: object) -> None:  # pylint: disable=redefined-builtin
        """Keeps the stub's request log out of the captured standard error."""


@pytest.fixture(name="stub")
def fixture_stub() -> Iterator[StubServer]:
    """Runs the stub on a free loopback port for one test."""
    server = StubServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture(name="token_file", autouse=True)
def fixture_token_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Creates a usable token file at the default location in a temporary home directory."""
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".config" / "sead" / "sims-operator-token"
    path.parent.mkdir(parents=True)
    path.write_text(f"{TOKEN}\n", encoding="ascii")
    path.chmod(0o600)
    return path


def run(port: int, *arguments: str) -> int:
    """Runs the script's main function and returns its exit code."""
    return sims_operator.main(["--port", str(port), *arguments])


@pytest.mark.parametrize(
    ("arguments", "path"),
    [
        (["capabilities"], "/identity/capabilities"),
        (["scopes"], "/identity/scopes"),
        (["binding-set", BINDING_SET_UUID], f"/identity/binding-sets/{BINDING_SET_UUID}"),
    ],
)
def test_command_sends_one_get_and_prints_json(
    stub: StubServer, capsys: pytest.CaptureFixture[str], arguments: list[str], path: str
) -> None:
    stub.body = json.dumps({"name": "Umeå"}).encode()

    assert run(stub.server_port, *arguments) == 0

    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"name": "Umeå"}
    assert "\n  " in captured.out
    assert captured.err == ""
    assert stub.requests == [("GET", path)]


def test_error_status_prints_status_and_detail(stub: StubServer, capsys: pytest.CaptureFixture[str]) -> None:
    stub.status = 404
    stub.body = b'{"detail": "Binding set not found"}'

    assert run(stub.server_port, "binding-set", BINDING_SET_UUID) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "404" in captured.err
    assert "Binding set not found" in captured.err


def test_invalid_json_prints_one_error_line(stub: StubServer, capsys: pytest.CaptureFixture[str]) -> None:
    stub.body = b"<html>not JSON</html>"

    assert run(stub.server_port, "scopes") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1


def test_redirect_is_not_followed(stub: StubServer, capsys: pytest.CaptureFixture[str]) -> None:
    stub.status = 302
    stub.location = "/identity/scopes"
    stub.body = b""

    assert run(stub.server_port, "capabilities") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "302" in captured.err
    assert stub.requests == [("GET", "/identity/capabilities")]


def test_connection_error_prints_one_line(capsys: pytest.CaptureFixture[str]) -> None:
    # A bound socket that does not listen refuses connections and keeps the port from being reused.
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        assert run(unused.getsockname()[1], "capabilities") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    "arguments",
    [
        ["--port", "{port}", "binding-set", "../scopes"],
        ["capabilities"],
        ["--port", "{port}", "resolve"],
        ["--port", "70000", "capabilities"],
    ],
)
def test_wrong_arguments_exit_2_without_a_request(stub: StubServer, arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        sims_operator.main([argument.format(port=stub.server_port) for argument in arguments])

    assert error.value.code == 2
    assert not stub.requests


def test_proxy_settings_are_ignored(stub: StubServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")

    assert run(stub.server_port, "scopes") == 0

    assert stub.requests == [("GET", "/identity/scopes")]


def test_token_is_sent_as_bearer_token_and_never_printed(stub: StubServer, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(stub.server_port, "scopes") == 0
    stub.status = 401
    stub.body = b'{"detail": "A valid bearer token is required"}'
    assert run(stub.server_port, "scopes") == 1

    assert stub.authorizations == [f"Bearer {TOKEN}"] * 2
    captured = capsys.readouterr()
    assert "401" in captured.err
    assert TOKEN not in captured.out + captured.err


def test_token_file_option_replaces_the_default(stub: StubServer, tmp_path: Path) -> None:
    other = tmp_path / "other-token"
    other.write_text("other-token-value", encoding="ascii")
    other.chmod(0o600)

    assert run(stub.server_port, "--token-file", str(other), "scopes") == 0

    assert stub.authorizations == ["Bearer other-token-value"]


@pytest.mark.parametrize(
    ("content", "mode", "message"),
    [
        (None, 0o600, "cannot be read"),
        (b"", 0o600, "is empty"),
        (b" \n", 0o600, "is empty"),
        (f"{TOKEN}\nsecond\n".encode(), 0o600, "more than one line"),
        (TOKEN.encode(), 0o640, "other users"),
        (TOKEN.encode(), 0o604, "other users"),
        (f"{TOKEN} x".encode(), 0o600, "valid token"),
        (f"{TOKEN}\u00e9".encode(), 0o600, "valid token"),
    ],
    ids=["missing", "empty", "blank", "two-lines", "group-readable", "world-readable", "space", "not-ascii"],
)
def test_unusable_token_file_stops_before_connecting(
    stub: StubServer, token_file: Path, capsys: pytest.CaptureFixture[str], content: bytes | None, mode: int, message: str
) -> None:
    if content is None:
        token_file.unlink()
    else:
        token_file.write_bytes(content)
        token_file.chmod(mode)

    assert run(stub.server_port, "scopes") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert message in captured.err
    assert TOKEN not in captured.err
    assert not stub.requests


def test_token_is_not_accepted_as_an_argument(stub: StubServer) -> None:
    with pytest.raises(SystemExit) as error:
        run(stub.server_port, "--token", TOKEN, "scopes")

    assert error.value.code == 2
    assert not stub.requests
