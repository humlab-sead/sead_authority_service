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


class StubServer(HTTPServer):
    """Records each request and answers all of them with the configured response."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.requests: list[tuple[str, str]] = []
        self.status = 200
        self.body = b"{}"
        self.location: str | None = None


class StubHandler(BaseHTTPRequestHandler):
    """Answers any method with the status and body set on the server."""

    server: StubServer

    def _answer(self) -> None:
        self.server.requests.append((self.command, self.path))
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
