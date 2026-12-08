"""Restores an older identity backup by the steps in `docs/SIMS/OPERATIONS.md`, "Restoring an older backup".

Uses a real `uvicorn main:app` process and the real backup and restore scripts. The tests create and
drop databases and roles. Run them only against a disposable PostgreSQL server that accepts local
connections without a password:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres \
        uv run pytest tests/identity/test_restore_drill_integration.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from tests.identity import test_two_instances_integration as instances
from tests.identity.test_two_instances_integration import free_port, psql, resolve, service_env, start_service, wait_until_alive

ROOT = Path(__file__).resolve().parents[2]

pytestmark = instances.pytestmark

# The two statements of the documented restore procedure, unchanged.
NEWER_SUBMISSIONS_SQL = """
select sc.scope_name, s.submission_name, s.created_at, bs.change_request_name
from sead_identity.submissions s
join sead_identity.source_scopes sc using (scope_uuid)
left join sead_identity.binding_sets bs using (submission_uuid)
where s.created_at > :'backup_time'
order by s.created_at;
"""

RAISE_ALLOCATOR_SQL = """
insert into sead_identity.internal_id_allocators (entity_type, next_internal_id, initialized_by)
values (:'entity_type', :highest + 1, 'restore')
on conflict (entity_type) do update
set next_internal_id = greatest(internal_id_allocators.next_internal_id, excluded.next_internal_id);
"""


def psql_with_variables(database: str, sql: str, **variables: str) -> str:
    """Runs SQL from standard input: psql does not expand variables in `-c` commands."""
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-d", database]
    for name, value in variables.items():
        command += ["-v", f"{name}={value}"]
    return subprocess.run(command, input=sql, check=True, capture_output=True, text=True).stdout.strip()


def contents(database: str) -> dict[str, str]:
    """Returns the rows, grants, default privileges and extensions of an identity database."""
    tables = psql(database, "-c", "select tablename from pg_tables where schemaname = 'sead_identity' order by 1").splitlines()
    rows = "select row_to_json(t)::text from sead_identity.{} t order by 1"
    result = {f"rows of {table}": psql(database, "-c", rows.format(table)) for table in tables}
    result["schema grants"] = psql(database, "-c", "select nspacl from pg_namespace where nspname = 'sead_identity'")
    result["table grants"] = psql(
        database,
        "-c",
        "select relname, relacl from pg_class where relnamespace = 'sead_identity'::regnamespace and relkind = 'r' order by 1",
    )
    result["default privileges"] = psql(
        database,
        "-c",
        "select pg_get_userbyid(defaclrole), defaclnamespace::regnamespace, defaclobjtype, defaclacl from pg_default_acl order by 1, 2, 3",
    )
    result["extensions"] = psql(database, "-c", "select extname from pg_extension order by 1")
    return result


class Tools:
    """Copies of the backup and restore scripts, so that a local `.env` file cannot reach them."""

    def __init__(self, path: Path) -> None:
        self.path = path
        (path / "scripts").mkdir()
        for name in ("backup_identity_schema.sh", "restore_identity_schema.sh"):
            shutil.copy2(ROOT / "scripts" / name, path / "scripts")

    def run(self, script: str, database: str, *args: str) -> subprocess.CompletedProcess:
        command = [str(self.path / "scripts" / script), "--database", database]
        command += ["--host", os.environ["PGHOST"], "--port", os.environ.get("PGPORT", "5432")]
        command += ["--user", os.environ.get("PGUSER", "postgres"), *args]
        env = {key: value for key, value in os.environ.items() if not key.startswith(("SEAD_", "BASH_ENV"))}
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)

    def backup(self, database: str) -> Path:
        output = self.path / f"{database}.dump"
        result = self.run("backup_identity_schema.sh", database, "--output", str(output))
        assert result.returncode == 0, result.stdout + result.stderr
        return output

    def restore(self, database: str, backup: Path) -> subprocess.CompletedProcess:
        return self.run("restore_identity_schema.sh", database, "--file", str(backup))


@pytest.fixture(name="tools")
def fixture_tools(tmp_path: Path) -> Tools:
    return Tools(tmp_path)


@pytest.fixture(name="identity_sql")
def fixture_identity_sql(tmp_path: Path) -> Path:
    path = tmp_path / "sead_identity.sql"
    bundle = subprocess.run([str(ROOT / "schema" / "build_identity_sql.sh")], check=True, capture_output=True, text=True).stdout
    path.write_text(bundle, encoding="utf-8")
    return path


@pytest.fixture(name="new_database")
def fixture_new_database() -> Iterator:
    """Returns a function that creates an empty database. All of them are dropped afterwards."""
    suffix = uuid.uuid4().hex[:10]
    names: list[str] = []
    # The roles must exist before the identity file runs, or it makes no grants.
    for role in ("sead_read", "sead_authority"):
        if not psql("postgres", "-c", f"select 1 from pg_roles where rolname = '{role}'"):
            psql("postgres", "-c", f"create role {role}")

    def create(kind: str) -> str:
        name = f"drill_{kind}_{suffix}"
        names.append(name)
        psql("postgres", "-c", f"create database {name}")
        return name

    try:
        yield create
    finally:
        for name in names:
            psql("postgres", "-c", f"drop database if exists {name} with (force)")


@contextmanager
def running_instance(sead_database: str, identity_database: str, log_file: Path) -> Iterator[httpx.Client]:
    port = free_port()
    process = start_service(service_env(sead_database, identity_database), port, log_file)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60) as client:
            wait_until_alive(process, client, log_file)
            yield client
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def test_restoring_an_older_backup_by_the_documented_steps(new_database, identity_sql: Path, tools: Tools, tmp_path: Path) -> None:
    sead, identity, restored = new_database("sead"), new_database("identity"), new_database("restored")
    psql(identity, "-f", str(identity_sql))
    psql(identity, "-c", "insert into sead_identity.internal_id_allocators (entity_type, next_internal_id) values ('site', 1000)")
    before_scope, after_scope = "sead://drill/before", "sead://drill/after"

    with running_instance(sead, identity, tmp_path / "before_restore.log") as client:
        [before] = resolve(client, before_scope, "site_name=Before")["outcomes"]
        recorded = contents(identity)
        backup = tools.backup(identity)
        backup_time = psql(identity, "-c", "select now()")
        [lost] = resolve(client, after_scope, "site_name=After")["outcomes"]
    # Step 1: the instance is stopped here.

    newer = psql_with_variables(identity, NEWER_SUBMISSIONS_SQL, backup_time=backup_time)
    assert after_scope in newer
    assert before_scope not in newer

    # Step 2: restore into an empty database, then run the identity file.
    result = tools.restore(restored, backup)
    assert result.returncode == 0, result.stdout + result.stderr
    psql(restored, "-f", str(identity_sql))

    assert "sead_authority" in recorded["table grants"] and "sead_authority" in recorded["default privileges"]
    assert "pgcrypto" in recorded["extensions"]
    assert contents(restored) == recorded

    # Step 4: raise the allocator above the highest ID issued, which only the old database knows.
    psql_with_variables(restored, RAISE_ALLOCATOR_SQL, entity_type="site", highest=str(lost["target_id"]))

    # Step 5.
    with running_instance(sead, restored, tmp_path / "after_restore.log") as client:
        [kept] = resolve(client, before_scope, "site_name=Before")["outcomes"]
        [again] = resolve(client, after_scope, "site_name=After")["outcomes"]

    assert kept["outcome"] == "matched"
    assert (kept["target_id"], kept["tracked_identity_uuid"]) == (before["target_id"], before["tracked_identity_uuid"])
    assert again["outcome"] == "new"
    assert again["target_id"] > lost["target_id"]


def test_the_allocator_statement_adds_a_missing_row_and_never_lowers_one(new_database, identity_sql: Path) -> None:
    identity = new_database("allocator")
    psql(identity, "-f", str(identity_sql))
    next_id = "select next_internal_id from sead_identity.internal_id_allocators where entity_type = 'site'"

    psql_with_variables(identity, RAISE_ALLOCATOR_SQL, entity_type="site", highest="500")
    assert psql(identity, "-c", next_id) == "501"

    psql_with_variables(identity, RAISE_ALLOCATOR_SQL, entity_type="site", highest="10")
    assert psql(identity, "-c", next_id) == "501"


def test_a_restore_without_a_role_from_the_backup_changes_nothing(new_database, identity_sql: Path, tools: Tools) -> None:
    identity, restored = new_database("identity"), new_database("restored")
    role = f"drill_reader_{uuid.uuid4().hex[:10]}"
    psql(identity, "-f", str(identity_sql))
    psql("postgres", "-c", f"create role {role}")
    try:
        psql(identity, "-c", f"grant usage on schema sead_identity to {role}")
        backup = tools.backup(identity)
    finally:
        psql(identity, "-c", f"drop owned by {role}")
        psql("postgres", "-c", f"drop role {role}")

    result = tools.restore(restored, backup)

    assert result.returncode != 0
    assert role in result.stderr
    assert psql(restored, "-c", "select count(*) from pg_namespace where nspname = 'sead_identity'") == "0"
    assert psql(restored, "-c", "select count(*) from pg_extension where extname = 'pgcrypto'") == "0"
