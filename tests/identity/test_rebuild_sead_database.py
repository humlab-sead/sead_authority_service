"""Tests for `scripts/rebuild_sead_database.sh`.

The tests create and drop databases and the `sead_authority` and `sead_read` roles. Run them only
against a disposable PostgreSQL server:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest tests/identity/test_rebuild_sead_database.py
"""

import os
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "rebuild_sead_database.sh"

pytestmark = pytest.mark.skipif(os.environ.get("IDENTITY_SQL_INTEGRATION") != "1", reason="Set IDENTITY_SQL_INTEGRATION=1 to run")


def psql(database: str, *args: str) -> str:
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-d", database, *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(name="sql_dir")
def fixture_sql_dir(tmp_path: Path) -> Path:
    """Stands in for the downloaded file. The real authority.sql needs a full SEAD database."""
    directory = tmp_path / "sql"
    directory.mkdir()
    (directory / "authority.sql").write_text("create schema authority;\ngrant usage on schema authority to public;\n", encoding="utf-8")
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


@pytest.fixture(name="identity_database")
def fixture_identity_database(database: str, tmp_path: Path):
    """A second database with the identity schema and one row. `database` creates the roles first."""
    name = f"{database}_identity"
    psql("postgres", "-c", f"create database {name}")
    try:
        install_identity(name, tmp_path)
        yield name
    finally:
        psql("postgres", "-c", f"drop database if exists {name} with (force)")


def install_identity(database: str, tmp_path: Path) -> None:
    identity_sql = tmp_path / "sead_identity.sql"
    bundle = subprocess.run([str(ROOT / "schema" / "build_identity_sql.sh")], check=True, capture_output=True, text=True).stdout
    identity_sql.write_text(bundle, encoding="utf-8")
    psql(database, "-f", str(identity_sql))
    psql(database, "-c", "insert into sead_identity.source_scopes (scope_name) values ('test://kept')")


def identity_contents(database: str) -> tuple[str, str]:
    """Returns the scope rows and the record of applied identity scripts."""
    return (
        psql(database, "-c", "select * from sead_identity.source_scopes order by scope_name"),
        psql(database, "-c", "select * from sead_identity.schema_migrations order by name"),
    )


def has_schema(database: str, schema: str) -> bool:
    return psql(database, "-c", f"select count(*) from pg_namespace where nspname = '{schema}'") == "1"


def rebuild_command(database: str) -> list[str]:
    return ["sh", "-c", f"psql -w -d postgres -c 'drop database {database}' && psql -w -d postgres -c 'create database {database}'"]


def run(database: str, sql_dir: Path, *options: str, command: list[str] | None = None, answer: str | None = None):
    args = [
        str(SCRIPT),
        "--database", database,
        "--host", os.environ["PGHOST"],
        "--port", os.environ["PGPORT"],
        "--user", os.environ["PGUSER"],
        "--sql-dir", str(sql_dir),
        *([] if answer is not None else ["--yes"]),
        *options,
        "--",
        *(command or rebuild_command(database)),
    ]  # fmt: skip
    return subprocess.run(args, input=answer or "", capture_output=True, text=True, check=False)


def test_a_rebuild_installs_authority_and_leaves_the_identity_database_alone(database: str, identity_database: str, sql_dir: Path) -> None:
    before = identity_contents(identity_database)

    result = run(database, sql_dir)

    assert result.returncode == 0, result.stdout + result.stderr
    assert has_schema(database, "authority")
    assert not has_schema(database, "sead_identity")
    assert identity_contents(identity_database) == before


def test_stops_before_the_rebuild_when_the_database_holds_identities(identity_database: str, sql_dir: Path, tmp_path: Path) -> None:
    before = identity_contents(identity_database)
    marker = tmp_path / "rebuilt"

    # A wrong answer is waiting, but the script must stop before it asks.
    result = run(identity_database, sql_dir, command=["touch", str(marker)], answer="wrong\n")

    assert result.returncode != 0
    assert "--discard-identity-schema" in result.stderr
    assert "Not confirmed" not in result.stderr
    assert not marker.exists()
    assert identity_contents(identity_database) == before


def test_rebuilds_a_database_with_identities_when_told_to_discard_them(identity_database: str, sql_dir: Path) -> None:
    result = run(identity_database, sql_dir, "--discard-identity-schema")

    assert result.returncode == 0, result.stdout + result.stderr
    assert has_schema(identity_database, "authority")
    assert not has_schema(identity_database, "sead_identity")


def test_stops_when_the_database_name_is_not_confirmed(database: str, sql_dir: Path, tmp_path: Path) -> None:
    marker = tmp_path / "rebuilt"

    result = run(database, sql_dir, command=["touch", str(marker)], answer="wrong\n")

    assert result.returncode != 0
    assert "Not confirmed" in result.stderr
    assert not marker.exists()


def test_skip_authority_leaves_the_schema_to_the_rebuild_command(database: str) -> None:
    """With --skip-authority nothing is downloaded: the release named here does not exist."""
    create_authority = f"psql -w -d {database} -c 'create schema authority; grant usage on schema authority to public'"
    command = ["sh", "-c", " && ".join([*rebuild_command(database)[2:], create_authority])]
    args = [
        str(SCRIPT),
        "--database", database,
        "--host", os.environ["PGHOST"],
        "--port", os.environ["PGPORT"],
        "--user", os.environ["PGUSER"],
        "--release", "no-such-release",
        "--skip-authority",
        "--yes",
        "--",
        *command,
    ]  # fmt: skip

    result = subprocess.run(args, capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Skipping authority.sql" in result.stdout
    assert has_schema(database, "authority")


def test_skip_authority_still_fails_when_the_rebuild_command_creates_no_authority_schema(database: str) -> None:
    args = [
        str(SCRIPT),
        "--database", database,
        "--host", os.environ["PGHOST"],
        "--port", os.environ["PGPORT"],
        "--user", os.environ["PGUSER"],
        "--skip-authority",
        "--yes",
        "--",
        *rebuild_command(database),
    ]  # fmt: skip

    result = subprocess.run(args, capture_output=True, text=True, check=False)

    assert result.returncode != 0
    assert not has_schema(database, "authority")
