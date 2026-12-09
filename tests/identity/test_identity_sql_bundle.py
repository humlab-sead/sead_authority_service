"""Tests for the single SQL file that installs or upgrades `sead_identity`.

The database tests create and drop databases and the `sead_authority` role. Run them only against a
disposable PostgreSQL server:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest tests/identity/test_identity_sql_bundle.py
"""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUILDER = ROOT / "schema" / "build_identity_sql.sh"
IDENTITY_DIR = ROOT / "schema" / "sql" / "identity"
GRANTS = "013_service_grants.sql"

needs_database = pytest.mark.skipif(os.environ.get("IDENTITY_SQL_INTEGRATION") != "1", reason="Set IDENTITY_SQL_INTEGRATION=1 to run")


def migration_names(directory: Path = IDENTITY_DIR) -> list[str]:
    return sorted(path.name for path in directory.glob("[0-9]*.sql"))


def build(directory: Path = IDENTITY_DIR) -> str:
    env = {**os.environ, "IDENTITY_SQL_DIR": str(directory)}
    return subprocess.run([str(BUILDER)], env=env, check=True, capture_output=True, text=True).stdout


def psql(database: str, *args: str, sql: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-d", database, *args]
    return subprocess.run(command, input=sql, check=check, capture_output=True, text=True)


def value(database: str, query: str) -> str:
    return psql(database, "-c", query).stdout.strip()


def apply_files(database: str, names: list[str]) -> None:
    """Install identity scripts one by one, as databases were installed before the applied-scripts table."""
    for name in names:
        psql(database, "-f", str(IDENTITY_DIR / name))


@pytest.fixture(name="database")
def fixture_database():
    name = f"identity_sql_{uuid.uuid4().hex[:10]}"
    psql("postgres", "-c", f"create database {name}")
    yield name
    psql("postgres", "-c", f"drop database {name} with (force)")


def test_bundle_contains_every_identity_script_once_in_order() -> None:
    bundle = build()

    positions = [bundle.index(f"-- >>> {name}\n") for name in migration_names()]

    assert all(bundle.count(f"-- >>> {name}\n") == 1 for name in migration_names())
    assert [name for _, name in sorted(zip(positions, migration_names()))][-1] == GRANTS
    assert positions == sorted(positions)


def test_bundle_stops_on_the_first_error() -> None:
    assert "\\set ON_ERROR_STOP on\n" in build()


@needs_database
def test_installs_an_empty_database_and_changes_nothing_on_a_second_run(database: str) -> None:
    psql(database, sql=build())
    psql(database, "-c", "insert into sead_identity.source_scopes (scope_name) values ('test://kept')")
    applied = value(database, "select string_agg(name || applied_at, ',' order by name) from sead_identity.schema_migrations")

    psql(database, sql=build())

    assert value(database, "select string_agg(name, ',' order by name collate \"C\") from sead_identity.schema_migrations") == ",".join(
        name for name in migration_names() if name != GRANTS
    )
    assert value(database, "select string_agg(name || applied_at, ',' order by name) from sead_identity.schema_migrations") == applied
    assert value(database, "select count(*) from sead_identity.source_scopes") == "4"


@needs_database
def test_adopts_a_database_installed_without_the_applied_scripts_table(database: str) -> None:
    apply_files(database, [name for name in migration_names() if name != GRANTS])
    psql(database, "-c", "insert into sead_identity.source_scopes (scope_name) values ('test://kept')")

    psql(database, sql=build())

    assert value(database, "select count(*) from sead_identity.schema_migrations") == str(len(migration_names()) - 1)
    assert value(database, "select count(*) from sead_identity.source_scopes") == "4"


@needs_database
def test_refuses_an_older_installation_and_leaves_it_unchanged(database: str) -> None:
    apply_files(database, [name for name in migration_names() if name < "010"])

    result = psql(database, sql=build(), check=False)

    assert result.returncode != 0
    assert "older than 012" in result.stderr
    assert value(database, "select to_regclass('sead_identity.schema_migrations') is null") == "t"


@needs_database
def test_applies_a_later_script_once(database: str, tmp_path: Path) -> None:
    psql(database, sql=build())
    newer = tmp_path / "identity"
    shutil.copytree(IDENTITY_DIR, newer)
    (newer / "014_later.sql").write_text("create table sead_identity.later (id integer);\n", encoding="utf-8")

    psql(database, sql=build(newer))
    psql(database, sql=build(newer))

    assert value(database, "select count(*) from sead_identity.schema_migrations where name = '014_later.sql'") == "1"


@needs_database
def test_grants_a_role_created_after_the_first_run(database: str) -> None:
    psql("postgres", "-c", "drop role if exists sead_authority")
    psql(database, sql=build())
    psql("postgres", "-c", "create role sead_authority")
    try:
        psql(database, sql=build())

        privileges = "select has_table_privilege('sead_authority', 'sead_identity.{}', '{}')"
        assert value(database, privileges.format("tracked_identities", "insert")) == "t"
        assert value(database, privileges.format("tracked_identities", "delete")) == "f"
        assert value(database, privileges.format("schema_migrations", "select")) == "t"
        assert value(database, privileges.format("schema_migrations", "insert")) == "f"
    finally:
        psql(database, "-c", "drop owned by sead_authority")
        psql("postgres", "-c", "drop role sead_authority")
