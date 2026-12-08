"""Tests for `scripts/rebuild_database_with_identity.sh`.

The tests create and drop databases and the `sead_authority` and `sead_read` roles. Run them only
against a disposable PostgreSQL server:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest tests/identity/test_rebuild_with_identity.py
"""

import os
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "rebuild_database_with_identity.sh"

pytestmark = pytest.mark.skipif(os.environ.get("IDENTITY_SQL_INTEGRATION") != "1", reason="Set IDENTITY_SQL_INTEGRATION=1 to run")


def psql(database: str, *args: str) -> str:
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-d", database, *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(name="sql_dir")
def fixture_sql_dir(tmp_path: Path) -> Path:
    """Stands in for the downloaded files. The real authority.sql needs a full SEAD database."""
    directory = tmp_path / "sql"
    directory.mkdir()
    (directory / "authority.sql").write_text("create schema authority;\ngrant usage on schema authority to public;\n", encoding="utf-8")
    bundle = subprocess.run([str(ROOT / "schema" / "build_identity_sql.sh")], check=True, capture_output=True, text=True).stdout
    (directory / "sead_identity.sql").write_text(bundle, encoding="utf-8")
    return directory


@pytest.fixture(name="database")
def fixture_database():
    name = f"rebuild_{uuid.uuid4().hex[:10]}"
    for role in ("sead_read", "sead_authority"):
        if not psql("postgres", "-c", f"select 1 from pg_roles where rolname = '{role}'"):
            psql("postgres", "-c", f"create role {role}")
    psql("postgres", "-c", f"create database {name}")
    yield name
    psql("postgres", "-c", f"drop database if exists {name} with (force)")


def install_identity(database: str, sql_dir: Path) -> None:
    psql(database, "-f", str(sql_dir / "sead_identity.sql"))
    psql(database, "-c", "insert into sead_identity.source_scopes (scope_name) values ('test://kept')")


def rebuild_command(database: str) -> list[str]:
    return ["sh", "-c", f"psql -w -d postgres -c 'drop database {database}' && psql -w -d postgres -c 'create database {database}'"]


def run(database: str, sql_dir: Path, tmp_path: Path, *options: str, command: list[str] | None = None, answer: str | None = None):
    args = [
        str(SCRIPT),
        "--database", database,
        "--host", os.environ["PGHOST"],
        "--port", os.environ["PGPORT"],
        "--user", os.environ["PGUSER"],
        "--sql-dir", str(sql_dir),
        "--backup-dir", str(tmp_path / "backups"),
        *([] if answer is not None else ["--yes"]),
        *options,
        "--",
        *(command or rebuild_command(database)),
    ]  # fmt: skip
    return subprocess.run(args, input=answer or "", capture_output=True, text=True, check=False)


def kept_rows(database: str) -> str:
    return psql(database, "-c", "select count(*) from sead_identity.source_scopes where scope_name = 'test://kept'")


def test_identity_data_survives_a_rebuild(database: str, sql_dir: Path, tmp_path: Path) -> None:
    install_identity(database, sql_dir)

    result = run(database, sql_dir, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert kept_rows(database) == "1"
    assert psql(database, "-c", "select count(*) from pg_namespace where nspname = 'authority'") == "1"


def test_a_failed_rebuild_can_be_resumed_from_the_backup(database: str, sql_dir: Path, tmp_path: Path) -> None:
    install_identity(database, sql_dir)
    drop_and_fail = ["sh", "-c", f"{rebuild_command(database)[2]} && exit 7"]

    failed = run(database, sql_dir, tmp_path, command=drop_and_fail)

    assert failed.returncode != 0
    assert "--backup-file" in failed.stderr
    [backup] = (tmp_path / "backups").glob("*.dump")

    resumed = run(database, sql_dir, tmp_path, "--backup-file", str(backup))

    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert kept_rows(database) == "1"


def test_stops_before_the_rebuild_when_there_is_no_identity_schema(database: str, sql_dir: Path, tmp_path: Path) -> None:
    marker = tmp_path / "rebuilt"

    result = run(database, sql_dir, tmp_path, command=["touch", str(marker)])

    assert result.returncode != 0
    assert "--no-identity-data" in result.stderr
    assert not marker.exists()


def test_installs_both_schemas_when_there_is_no_identity_data_to_keep(database: str, sql_dir: Path, tmp_path: Path) -> None:
    result = run(database, sql_dir, tmp_path, "--no-identity-data")

    assert result.returncode == 0, result.stdout + result.stderr
    assert psql(database, "-c", "select to_regclass('sead_identity.schema_migrations') is not null") == "t"


def test_stops_when_the_database_name_is_not_confirmed(database: str, sql_dir: Path, tmp_path: Path) -> None:
    install_identity(database, sql_dir)
    marker = tmp_path / "rebuilt"

    result = run(database, sql_dir, tmp_path, command=["touch", str(marker)], answer="wrong\n")

    assert result.returncode != 0
    assert not marker.exists()
