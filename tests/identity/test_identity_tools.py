"""Tests which database the identity tools and the schema installer connect to.

No database is used. The scripts are copied into a temporary directory, so that a local `.env`
file cannot reach them, and `psql`, `pg_dump` and `pg_restore` are replaced by programs that
record how they were called.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

SEAD = {"HOST": "sead-host", "PORT": "1111", "USER": "sead-user", "DBNAME": "sead_db", "PASSWORD": "sead-secret"}
IDENTITY = {"HOST": "identity-host", "PORT": "2222", "USER": "identity-user", "DBNAME": "identity_db", "PASSWORD": "identity-secret"}

FAKE_PROGRAM = """#!{python}
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"program": name, "args": args, "password": os.environ.get("PGPASSWORD")}}) + "\\n")
for arg in args:
    if name == "pg_dump" and arg.startswith("--file="):
        Path(arg.removeprefix("--file=")).write_text("dump", encoding="utf-8")
    if name == "pg_restore" and arg == "--list":
        print("1; 2615 1 SCHEMA - sead_identity postgres")
if name == "psql" and any("pg_namespace" in arg for arg in args):
    print("0")
"""


def variables(**groups: dict[str, str]) -> dict[str, str]:
    prefixes = {"sead": "SEAD_AUTHORITY_OPTIONS_DATABASE", "identity": "SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE"}
    return {f"{prefixes[group]}_{field}": value for group, values in groups.items() for field, value in values.items()}


class Sandbox:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.log = path / "calls.jsonl"
        shutil.copytree(ROOT / "scripts", path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "schema", path / "schema", ignore=shutil.ignore_patterns("generated", "authority_schema.sql"))
        (path / "schema" / "authority_schema.sql").write_text("select 1;\n", encoding="utf-8")
        (path / "bin").mkdir()
        shutil.copy2(ROOT / "deployment" / "container" / "bin" / "scheduled_identity_backup.sh", path / "bin")
        shutil.copy2(ROOT / "scripts" / "backup_identity_schema.sh", path / "bin")
        (path / "fake").mkdir()
        for name in ("psql", "pg_dump", "pg_restore"):
            program = path / "fake" / name
            program.write_text(FAKE_PROGRAM.format(python=sys.executable, log=str(self.log)), encoding="utf-8")
            program.chmod(0o755)

    def run(self, script: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        # BASH_ENV is run by every script and could put the real programs first on PATH again.
        environment = {key: value for key, value in os.environ.items() if not key.startswith(("SEAD_", "PG", "BASH_ENV"))}
        environment.update({"HOME": str(self.path), "PATH": f"{self.path / 'fake'}{os.pathsep}{os.environ['PATH']}"})
        environment.update(env or {})
        command = [str(self.path / script), *args]
        return subprocess.run(command, cwd=self.path, env=environment, capture_output=True, text=True, check=False)

    def calls(self, program: str) -> list[dict]:
        if not self.log.exists():
            return []
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [call for call in calls if call["program"] == program]


@pytest.fixture(name="sandbox")
def fixture_sandbox(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


def connection(call: dict) -> tuple[str, str, str, str]:
    """Returns (host, port, user, database) from `--host=x` or `-h x` arguments."""
    args = call["args"]
    values = []
    for long_name, short_name in (("--host", "-h"), ("--port", "-p"), ("--username", "-U"), ("--dbname", "-d")):
        joined = [arg.removeprefix(f"{long_name}=") for arg in args if arg.startswith(f"{long_name}=")]
        values.append(joined[0] if joined else args[args.index(short_name) + 1])
    return tuple(values)


def target(group: dict[str, str], database: str | None = None) -> tuple[str, str, str, str]:
    return group["HOST"], group["PORT"], group["USER"], database or group["DBNAME"]


def test_backup_does_not_fall_back_to_the_sead_database(sandbox: Sandbox) -> None:
    result = sandbox.run("scripts/backup_identity_schema.sh", env=variables(sead=SEAD))

    assert result.returncode != 0, result.stdout
    assert not sandbox.calls("pg_dump")


def test_backup_reads_the_identity_database_settings(sandbox: Sandbox) -> None:
    result = sandbox.run("scripts/backup_identity_schema.sh", env=variables(sead=SEAD, identity=IDENTITY))

    assert result.returncode == 0, result.stderr
    [dump] = sandbox.calls("pg_dump")
    assert connection(dump) == target(IDENTITY)


def test_restore_reads_the_identity_database_settings(sandbox: Sandbox) -> None:
    (sandbox.path / "backup.dump").write_text("dump", encoding="utf-8")

    result = sandbox.run(
        "scripts/restore_identity_schema.sh", "--file", "backup.dump", "--database", "copy", env=variables(sead=SEAD, identity=IDENTITY)
    )

    assert result.returncode == 0, result.stderr
    assert {connection(call) for call in sandbox.calls("psql")} == {target(IDENTITY, "copy")}


def test_restore_still_requires_the_database_option(sandbox: Sandbox) -> None:
    (sandbox.path / "backup.dump").write_text("dump", encoding="utf-8")

    result = sandbox.run("scripts/restore_identity_schema.sh", "--file", "backup.dump", env=variables(identity=IDENTITY))

    assert result.returncode != 0
    assert not sandbox.calls("psql")


def test_scheduled_backup_backs_up_the_identity_database(sandbox: Sandbox) -> None:
    settings = variables(sead=SEAD, identity=IDENTITY)
    (sandbox.path / ".env").write_text("".join(f"{key}={value}\n" for key, value in settings.items()), encoding="utf-8")

    result = sandbox.run("bin/scheduled_identity_backup.sh")

    assert result.returncode == 0, result.stderr
    [dump] = sandbox.calls("pg_dump")
    assert connection(dump) == target(IDENTITY)
    assert dump["password"] == IDENTITY["PASSWORD"]
    [backup] = (sandbox.path / "backups" / "sead_identity").glob("*.dump")
    assert backup.name.startswith(f"sead_identity_{IDENTITY['DBNAME']}_")


def deployments(sandbox: Sandbox) -> list[tuple[str, tuple[str, str, str, str]]]:
    """Returns (schema, connection) for every SQL file that was run."""
    result = []
    for call in sandbox.calls("psql"):
        sql_file = call["args"][call["args"].index("-f") + 1]
        result.append(("authority" if sql_file == "schema/authority_schema.sql" else "sead_identity", connection(call)))
    return result


def create_schema(sandbox: Sandbox, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return sandbox.run("schema/create_schema.sh", "--no-generate", "--deploy", *args, env=env)


def test_each_schema_is_installed_into_its_own_database(sandbox: Sandbox) -> None:
    result = create_schema(sandbox, env=variables(sead=SEAD, identity=IDENTITY))

    assert result.returncode == 0, result.stdout + result.stderr
    assert deployments(sandbox) == [("authority", target(SEAD)), ("sead_identity", target(IDENTITY))]


def test_an_option_applies_to_every_selected_schema(sandbox: Sandbox) -> None:
    result = create_schema(sandbox, "--database", "x", env=variables(sead=SEAD, identity=IDENTITY))

    assert result.returncode == 0, result.stdout + result.stderr
    assert deployments(sandbox) == [("authority", target(SEAD, "x")), ("sead_identity", target(IDENTITY, "x"))]


def test_the_identity_schema_alone_uses_the_identity_database(sandbox: Sandbox) -> None:
    result = create_schema(sandbox, "--schema", "sead_identity", env=variables(sead=SEAD, identity=IDENTITY))

    assert result.returncode == 0, result.stdout + result.stderr
    assert deployments(sandbox) == [("sead_identity", target(IDENTITY))]


def test_nothing_is_deployed_when_one_target_is_incomplete(sandbox: Sandbox) -> None:
    result = create_schema(sandbox, env=variables(sead=SEAD))

    assert result.returncode != 0
    assert not sandbox.calls("psql")


def test_the_authority_schema_needs_no_identity_settings(sandbox: Sandbox) -> None:
    result = create_schema(sandbox, "--schema", "authority", env=variables(sead=SEAD))

    assert result.returncode == 0, result.stdout + result.stderr
    assert deployments(sandbox) == [("authority", target(SEAD))]
