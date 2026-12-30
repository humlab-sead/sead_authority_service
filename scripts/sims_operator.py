#!/usr/bin/env python3
"""Reads SIMS identity data from a SEAD Authority Service on this computer.

It sends only GET requests and changes nothing. It is the tool for reading binding
sets: bin/sims-allocate in sead_change_control, which gets IDs for change requests,
has no commands for that.

It connects to 127.0.0.1 only: either on the deployment host itself, or on an
operator's computer through an SSH tunnel to that host. It needs only the Python
standard library, so this single file can be copied to another computer.

The service needs an operator token. The script reads it from
~/.config/sead/sims-operator-token, or from the file named by --token-file. The
file holds one line and must not be readable by other users (chmod 600).

Usage:
  python3 sims_operator.py --port PORT capabilities
  python3 sims_operator.py --port PORT scopes
  python3 sims_operator.py --port PORT binding-set UUID

Exit codes: 0 when the data was printed, 1 when the token file cannot be used or
the request failed, 2 for wrong arguments.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import stat
import sys
import uuid
from pathlib import Path

HOST = "127.0.0.1"
TIMEOUT_SECONDS = 10
DEFAULT_TOKEN_FILE = "~/.config/sead/sims-operator-token"


class TokenFileError(Exception):
    """Raised when the token file cannot be used. The message never contains the token."""


def parse_port(value: str) -> int:
    """Returns the port as a number. Raises ValueError outside 1-65535."""
    port = int(value)
    if not 1 <= port <= 65535:
        raise ValueError(value)
    return port


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    """Reads the command line. Exits with code 2 when it is wrong."""
    parser = argparse.ArgumentParser(description="Read SIMS identity data through the private path. Changes nothing.", allow_abbrev=False)
    parser.add_argument("--port", type=parse_port, required=True, help="local port of the service or of the SSH tunnel")
    parser.add_argument("--token-file", default=DEFAULT_TOKEN_FILE, help="file with the operator token (default: %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities", help="show the identity rules for each entity type")
    commands.add_parser("scopes", help="list the known source scopes")
    binding_set = commands.add_parser("binding-set", help="show one binding set")
    binding_set.add_argument("uuid", type=uuid.UUID, help="UUID of the binding set")
    return parser.parse_args(argv)


def read_token(file_name: str) -> str:
    """Returns the token from a file with one line. Raises TokenFileError when the file cannot be used."""
    path = Path(file_name).expanduser()
    try:
        with path.open("rb") as file:
            if os.fstat(file.fileno()).st_mode & (stat.S_IRGRP | stat.S_IROTH):
                raise TokenFileError(f"Token file {path} can be read by other users; run: chmod 600 {path}")
            lines = file.read().splitlines()
    except OSError as error:
        raise TokenFileError(f"Token file {path} cannot be read: {error.strerror}") from error
    if not lines or not lines[0].strip():
        raise TokenFileError(f"Token file {path} is empty")
    if len(lines) > 1:
        raise TokenFileError(f"Token file {path} has more than one line")
    try:
        token = lines[0].strip().decode("ascii")
    except UnicodeDecodeError:
        token = ""
    if not token.isprintable() or not token or " " in token:
        raise TokenFileError(f"Token file {path} does not contain a valid token")
    return token


def request_path(arguments: argparse.Namespace) -> str:
    """Returns the API path for the chosen command."""
    if arguments.command == "binding-set":
        return f"/identity/binding-sets/{arguments.uuid}"
    return f"/identity/{arguments.command}"


def error_detail(body: bytes) -> str:
    """Returns the `detail` value of an error response, or an empty string when there is none."""
    try:
        content = json.loads(body)
    except ValueError:
        return ""
    detail = content.get("detail", "") if isinstance(content, dict) else ""
    return detail if isinstance(detail, str) else json.dumps(detail)


def main(argv: list[str] | None = None) -> int:
    """Sends one GET request, prints the JSON response and returns the exit code."""
    arguments = parse_arguments(argv)
    try:
        token = read_token(arguments.token_file)
    except TokenFileError as error:
        print(error, file=sys.stderr)
        return 1
    # http.client ignores proxy settings and does not follow redirects, so the request stays on this computer or in the tunnel.
    connection = http.client.HTTPConnection(HOST, arguments.port, timeout=TIMEOUT_SECONDS)
    try:
        connection.request("GET", request_path(arguments), headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            print(f"HTTP {response.status} {error_detail(body)}".rstrip(), file=sys.stderr)
            return 1
        content = json.loads(body)
    except (OSError, http.client.HTTPException) as error:
        print(f"Request to {HOST}:{arguments.port} failed: {error!r}", file=sys.stderr)
        return 1
    except ValueError:
        print("The response is not valid JSON.", file=sys.stderr)
        return 1
    finally:
        connection.close()
    print(json.dumps(content, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
