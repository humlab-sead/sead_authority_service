"""Tests the backfill and coverage commands on disposable databases.

The SEAD database is built from the entity set file: one table for each entity type, the two
record tables and one child table with a sequence. The identity schema is installed from
``schema/build_identity_sql.sh``. The tests create and drop databases and one role. Run them only
against a disposable PostgreSQL server that accepts local connections without a password:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres \
        uv run pytest tests/identity/test_backfill_integration.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg
import pytest
import yaml

from src.identity_backfill.entity_set import load_entity_set
from tests.identity.test_two_instances_integration import ROOT, free_port, psql, service_env, start_service, wait_until_alive

pytestmark = pytest.mark.skipif(
    os.environ.get("IDENTITY_SQL_INTEGRATION") != "1" or os.environ.get("PGHOST") not in ("127.0.0.1", "localhost"),
    reason="Set IDENTITY_SQL_INTEGRATION=1 and PGHOST to a disposable local PostgreSQL server to run",
)

ENTITY_SET = load_entity_set()
TABLES = {entity.entity_type: entity for entity in ENTITY_SET.entities}
STATE_S_SQL = Path(__file__).parent / "sql" / "make_state_s.sql"
CHILD_SEQUENCE = "tbl_site_children_site_child_id_seq"

# IDs of the rows that the template SEAD database has. All other tables are empty.
ROWS = {"site": (1, 2), "record_type": (0, 1), "dataset": (1,), "unit": (1,)}
ROW_COUNT = sum(len(ids) for ids in ROWS.values())


def sead_schema() -> str:
    """Return SQL for a SEAD database that is not yet in state S: UUID columns have defaults."""
    statements = [
        f"create table public.{entity.table_name} ({entity.id_column} integer primary key, "
        f"{entity.uuid_column} uuid default gen_random_uuid());"
        for entity in ENTITY_SET.entities
    ]
    statements.append(
        "create table public.tbl_tracked_entity_types (tracked_entity_type_id serial primary key, "
        "entity_type text not null, table_name text not null, uuid_column_name text not null);"
    )
    statements.append(
        "create table public.tbl_submission_tracked_entities (submission_tracked_entity_id serial primary key, "
        "submission_id integer not null, tracked_entity_type_id integer not null "
        "references public.tbl_tracked_entity_types, entity_uuid uuid not null);"
    )
    statements.append("create table public.tbl_site_children (site_child_id serial primary key, site_id integer);")
    statements += [
        "insert into public.tbl_tracked_entity_types (entity_type, table_name, uuid_column_name) "
        f"values ('{entity.entity_type}', '{entity.table_name}', '{entity.uuid_column}');"
        for entity in ENTITY_SET.entities
    ]
    for entity_type, ids in ROWS.items():
        entity = TABLES[entity_type]
        values = ", ".join(f"({row_id})" for row_id in ids)
        statements.append(f"insert into public.{entity.table_name} ({entity.id_column}) values {values};")
    # Staging has sequences of empty tables that return 2 next.
    statements.append(f"select setval('public.{CHILD_SEQUENCE}', 1, true);")
    return "\n".join(statements)


@dataclass
class Databases:
    sead: str
    identity: str


@pytest.fixture(name="templates", scope="module")
def fixture_templates(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, str, str]]:
    """Create a SEAD database in state S, an identity database and a read-only role."""
    tmp_path = tmp_path_factory.mktemp("backfill")
    suffix = uuid.uuid4().hex[:10]
    sead, identity, reader = f"sead_template_{suffix}", f"identity_template_{suffix}", f"sead_reader_{suffix}"
    schema_file = tmp_path / "sead.sql"
    schema_file.write_text(sead_schema(), encoding="utf-8")
    identity_file = tmp_path / "identity.sql"
    bundle = subprocess.run([str(ROOT / "schema" / "build_identity_sql.sh")], check=True, capture_output=True, text=True).stdout
    identity_file.write_text(bundle, encoding="utf-8")

    try:
        for database in (sead, identity):
            psql("postgres", "-c", f"create database {database}")
        psql(sead, "-f", str(schema_file))
        psql(sead, "-f", str(STATE_S_SQL))
        psql(identity, "-f", str(identity_file))
        psql("postgres", "-c", f"create role {reader} login")
        psql(sead, "-c", f"grant usage on schema public to {reader}; grant select on all tables in schema public to {reader}")
        yield sead, identity, reader
    finally:
        for database in (sead, identity):
            psql("postgres", "-c", f"drop database if exists {database} with (force)")
        psql("postgres", "-c", f"drop role if exists {reader}")


@pytest.fixture(name="databases")
def fixture_databases(templates: tuple[str, str, str]) -> Iterator[Databases]:
    """Copy the two template databases for one test."""
    sead_template, identity_template, reader = templates
    suffix = uuid.uuid4().hex[:10]
    databases = Databases(f"sead_{suffix}", f"identity_{suffix}")
    try:
        psql("postgres", "-c", f"create database {databases.sead} template {sead_template}")
        # A database copy does not keep the schema grants of public, so give them again.
        psql(databases.sead, "-c", f"grant usage on schema public to {reader}")
        psql("postgres", "-c", f"create database {databases.identity} template {identity_template}")
        yield databases
    finally:
        for database in (databases.sead, databases.identity):
            psql("postgres", "-c", f"drop database if exists {database} with (force)")


def command(databases: Databases, script: str, *args: str, sead_user: str | None = None) -> tuple[list[str], dict[str, str]]:
    env = service_env(databases.sead, databases.identity)
    if sead_user:
        env["SEAD_AUTHORITY_OPTIONS_DATABASE_USER"] = sead_user
    return [sys.executable, "-m", f"src.scripts.{script}", *args], env


def run(databases: Databases, script: str, *args: str, sead_user: str | None = None) -> subprocess.CompletedProcess:
    argv, env = command(databases, script, *args, sead_user=sead_user)
    return subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=120)


def backfill(databases: Databases, *args: str) -> subprocess.CompletedProcess:
    return run(databases, "backfill_identities", *args)


def coverage(databases: Databases, **kwargs: str) -> subprocess.CompletedProcess:
    return run(databases, "check_identity_coverage", **kwargs)


def expect(result: subprocess.CompletedProcess, status: int, *lines: str) -> None:
    """Assert the exit status, and that the output has each of the lines."""
    output = result.stdout + result.stderr
    assert result.returncode == status, output
    for line in lines:
        assert line in result.stdout, output


def identity_contents(identity: str) -> dict[str, str]:
    """Return every row of every table in the identity schema."""
    tables = psql(identity, "-c", "select tablename from pg_tables where schemaname = 'sead_identity' order by 1").splitlines()
    return {table: psql(identity, "-c", f"select row_to_json(t)::text from sead_identity.{table} t order by 1") for table in tables}


def sead_uuid(databases: Databases, entity_type: str, row_id: int) -> str:
    entity = TABLES[entity_type]
    query = f"select {entity.uuid_column} from public.{entity.table_name} where {entity.id_column} = {row_id}"
    return psql(databases.sead, "-c", query)


def add_identity(databases: Databases, entity_type: str, aggregate_id: int, uid: str | None = None, state: str = "materialized") -> None:
    psql(
        databases.identity,
        "-c",
        "insert into sead_identity.tracked_identities (tracked_identity_uuid, entity_type, aggregate_id, lifecycle_state) "
        f"values ('{uid or uuid.uuid4()}', '{entity_type}', {aggregate_id}, '{state}')",
    )


def set_allocator(databases: Databases, entity_type: str, next_id: int) -> None:
    psql(
        databases.identity,
        "-c",
        "insert into sead_identity.internal_id_allocators (entity_type, next_internal_id, initialized_by) "
        f"values ('{entity_type}', {next_id}, 'test') "
        "on conflict (entity_type) do update set next_internal_id = excluded.next_internal_id",
    )


def allocators(databases: Databases) -> dict[str, tuple[int, str]]:
    rows = psql(
        databases.identity,
        "-c",
        "select entity_type, next_internal_id, initialized_by from sead_identity.internal_id_allocators",
    ).splitlines()
    return {entity_type: (int(next_id), by) for entity_type, next_id, by in (row.split("|") for row in rows)}


def identity_count(databases: Databases) -> int:
    return int(psql(databases.identity, "-c", "select count(*) from sead_identity.tracked_identities"))


def test_first_run_registers_every_row_and_adds_every_allocator(databases: Databases) -> None:
    expect(backfill(databases, "--execute"), 0, f"total: {ROW_COUNT}, 0", "Committed.")

    registered = psql(
        databases.identity,
        "-c",
        "select entity_type, aggregate_id, tracked_identity_uuid, lifecycle_state, created_by, materialized_at is not null "
        "from sead_identity.tracked_identities",
    ).splitlines()
    assert sorted(registered) == sorted(
        f"{entity_type}|{row_id}|{sead_uuid(databases, entity_type, row_id)}|materialized|sead-backfill|t"
        for entity_type, ids in ROWS.items()
        for row_id in ids
    )
    next_ids = allocators(databases)
    assert len(next_ids) == len(ENTITY_SET.entities) == 71
    assert next_ids["site"] == (3, "sead-backfill")
    assert next_ids["record_type"][0] == 2
    assert next_ids["colour"][0] == 1
    expect(coverage(databases), 0, "No findings")


def test_a_rerun_changes_nothing_and_then_adds_only_new_rows(databases: Databases) -> None:
    expect(backfill(databases, "--execute"), 0)
    first = identity_contents(databases.identity)

    expect(backfill(databases, "--execute"), 0, f"total: 0, {ROW_COUNT}")
    assert identity_contents(databases.identity) == first

    psql(databases.sead, "-c", "insert into public.tbl_sites (site_id, site_uuid) values (3, gen_random_uuid())")
    expect(backfill(databases, "--execute"), 0, f"total: 1, {ROW_COUNT}")
    assert identity_count(databases) == ROW_COUNT + 1
    assert allocators(databases)["site"][0] == 4


def test_a_run_without_execute_writes_nothing(databases: Databases) -> None:
    before = identity_contents(databases.identity)

    expect(backfill(databases), 0, f"total: {ROW_COUNT}, 0", "Trial run")

    assert identity_contents(databases.identity) == before


def assert_refused(databases: Databases, *lines: str) -> None:
    """Assert that the backfill reports each line, exits with 1 and leaves the identity tables unchanged."""
    before = identity_contents(databases.identity)
    expect(backfill(databases, "--execute"), 1, *lines, "Nothing was written.")
    assert identity_contents(databases.identity) == before


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("insert into public.tbl_sites values (4235, gen_random_uuid())", "reserved_site_id: site: 1 [4235]"),
        ("alter table public.tbl_units drop column unit_uuid", "missing_column: unit (tbl_units.unit_uuid)"),
        ("drop table public.tbl_units", "missing_table: unit (tbl_units)"),
        ("update public.tbl_sites set site_uuid = null where site_id = 2", "missing_uuid: site: 1 [2]"),
        (
            "alter table public.tbl_sites alter column site_uuid set default gen_random_uuid()",
            "column_default: site (tbl_sites.site_uuid)",
        ),
        ("alter table public.tbl_sites alter column site_id set default 9", "column_default: site (tbl_sites.site_id)"),
        (
            "insert into public.tbl_site_children (site_child_id) values (5)",
            f"sequence_behind: tbl_site_children ({CHILD_SEQUENCE} returns 1 next, the highest ID is 5)",
        ),
        (
            f"select setval('public.{CHILD_SEQUENCE}', 1, true)",
            f"sequence_not_reset: tbl_site_children ({CHILD_SEQUENCE} returns 2 next, the table is empty)",
        ),
    ],
)
def test_each_precondition_stops_the_backfill(databases: Databases, statement: str, expected: str) -> None:
    psql(databases.sead, "-c", statement)

    assert_refused(databases, expected)


def test_a_uuid_shared_by_two_rows_stops_the_backfill(databases: Databases) -> None:
    site_uuid = sead_uuid(databases, "site", 1)
    psql(databases.sead, "-c", f"update public.tbl_record_types set record_type_uuid = '{site_uuid}' where record_type_id = 1")

    assert_refused(databases, "shared_uuid: record_type: 1 [1]", "shared_uuid: site: 1 [1]")


def add_two_identities(databases: Databases) -> None:
    # The unique index prevents this today, so the test removes it.
    psql(databases.identity, "-c", "drop index sead_identity.tracked_identities_entity_aggregate_id_unique_idx")
    add_identity(databases, "site", 1, sead_uuid(databases, "site", 1))
    add_identity(databases, "site", 1)


@pytest.mark.parametrize(
    ("conflict", "expected"),
    [
        ("two_identities", "multiple_identities: site: 1 [1]"),
        ("other_uuid", "uuid_mismatch: site: 1 [1]"),
        ("uuid_elsewhere", "uuid_used_elsewhere: site: 1 [1]"),
        ("invalidated", "invalidated_identity: site: 1 [1]"),
        ("allocated", "unfinished_identity: site: 1 [1]"),
        ("pending_materialization", "unfinished_identity: site: 1 [1]"),
    ],
)
def test_each_conflict_stops_the_backfill(databases: Databases, conflict: str, expected: str) -> None:
    uid = sead_uuid(databases, "site", 1)
    if conflict == "two_identities":
        add_two_identities(databases)
    elif conflict == "other_uuid":
        add_identity(databases, "site", 1)
    elif conflict == "uuid_elsewhere":
        add_identity(databases, "site", 99, uid)
    else:
        add_identity(databases, "site", 1, uid, state=conflict)

    assert_refused(databases, expected)


def test_faults_in_two_entity_types_are_both_reported(databases: Databases) -> None:
    psql(databases.sead, "-c", "update public.tbl_record_types set record_type_uuid = null where record_type_id = 0")
    add_identity(databases, "site", 2)

    assert_refused(databases, "missing_uuid: record_type: 1 [0]", "uuid_mismatch: site: 1 [2]")


def test_a_coverage_finding_after_the_inserts_rolls_the_backfill_back(databases: Databases) -> None:
    psql(databases.sead, "-c", "delete from public.tbl_tracked_entity_types where entity_type = 'unit'")

    assert_refused(databases, f"total: {ROW_COUNT}, 0", "entity_type_missing: unit (tbl_units.unit_uuid)")


def test_the_backfill_gives_up_when_it_cannot_lock_sead(databases: Databases) -> None:
    server = {"host": os.environ["PGHOST"], "port": os.environ.get("PGPORT", "5432"), "user": os.environ.get("PGUSER", "postgres")}
    with psycopg.connect(dbname=databases.sead, **server) as writer:
        writer.execute("insert into public.tbl_sites values (3, gen_random_uuid())")
        result = backfill(databases, "--execute")
        writer.rollback()

    expect(result, 2)
    assert "lock timeout" in result.stderr
    assert identity_count(databases) == 0


def test_the_backfill_gives_up_when_it_cannot_lock_sims_and_releases_sead(databases: Databases) -> None:
    server = {"host": os.environ["PGHOST"], "port": os.environ.get("PGPORT", "5432"), "user": os.environ.get("PGUSER", "postgres")}
    with psycopg.connect(dbname=databases.identity, **server) as blocker:
        blocker.execute("lock table sead_identity.tracked_identities in row exclusive mode")
        result = backfill(databases, "--execute")
        blocker.rollback()

    expect(result, 2)
    assert "lock timeout" in result.stderr
    assert identity_count(databases) == 0
    psql(databases.sead, "-c", "insert into public.tbl_sites values (3, gen_random_uuid())")


def on_allocator_insert(databases: Databases, body: str, *, at_commit: bool = False) -> None:
    """Run ``body`` in the identity database while the backfill adds the allocators, or when it commits them."""
    trigger = "create constraint trigger" if at_commit else "create trigger"
    timing = "deferrable initially deferred" if at_commit else ""
    psql(
        databases.identity,
        "-c",
        f"create function public.during_backfill() returns trigger language plpgsql as $$ begin {body} return null; end $$; "
        f"{trigger} during_backfill after insert on sead_identity.internal_id_allocators "
        f"{timing} for each row execute function public.during_backfill()",
    )


def end_sead_session(databases: Databases) -> str:
    """Return a statement that ends the backfill's SEAD session, which releases its table locks."""
    return (
        "perform pg_terminate_backend(pid, 5000) from pg_stat_activity "
        f"where datname = '{databases.sead}' and state = 'idle in transaction';"
    )


def test_nothing_is_committed_when_the_sead_session_is_lost(databases: Databases) -> None:
    on_allocator_insert(databases, end_sead_session(databases))
    before = identity_contents(databases.identity)

    result = backfill(databases, "--execute")

    expect(result, 2)
    assert "Could not run" in result.stderr
    assert "The SEAD connection was lost" in result.stderr, result.stderr
    assert identity_contents(databases.identity) == before


def test_a_sead_failure_after_the_commit_is_reported_as_committed(databases: Databases) -> None:
    on_allocator_insert(databases, end_sead_session(databases), at_commit=True)

    result = backfill(databases, "--execute")

    expect(result, 0, "Committed.", "after the identities were committed", "check_identity_coverage")
    assert identity_count(databases) == ROW_COUNT


def test_an_idle_transaction_timeout_on_sead_does_not_release_the_locks(databases: Databases) -> None:
    psql("postgres", "-c", f"alter database {databases.sead} set idle_in_transaction_session_timeout = '200ms'")
    on_allocator_insert(databases, "perform pg_sleep(0.02);")

    expect(backfill(databases, "--execute"), 0, "Committed.")
    assert identity_count(databases) == ROW_COUNT


def test_allocators_are_raised_but_never_lowered(databases: Databases) -> None:
    set_allocator(databases, "site", 1)  # below the highest ID, 2
    set_allocator(databases, "record_type", 1)  # equal to the highest ID, 1
    set_allocator(databases, "dataset", 100)  # above the highest ID, 1
    psql(databases.sead, "-c", "create sequence public.feature_ids owned by public.tbl_features.feature_id")
    psql(databases.sead, "-c", "select setval('public.feature_ids', 50)")

    expect(backfill(databases, "--execute"), 0)

    next_ids = allocators(databases)
    assert next_ids["site"] == (3, "test")
    assert next_ids["record_type"] == (2, "test")
    assert next_ids["dataset"] == (100, "test")
    assert next_ids["feature"] == (51, "sead-backfill")


def test_a_sims_only_identity_is_information(databases: Databases) -> None:
    expect(backfill(databases, "--execute"), 0)
    add_identity(databases, "site", 999, state="allocated")
    set_allocator(databases, "site", 1000)

    expect(coverage(databases), 0, "info sims_only: site: 1 [999]", "No findings")


def test_coverage_reports_every_difference(databases: Databases) -> None:
    expect(backfill(databases, "--execute"), 0)
    recorded = str(uuid.uuid4())
    psql(databases.identity, "-c", "delete from sead_identity.tracked_identities where entity_type = 'site' and aggregate_id = 1")
    psql(
        databases.identity,
        "-c",
        f"update sead_identity.tracked_identities set tracked_identity_uuid = '{uuid.uuid4()}' "
        "where entity_type = 'site' and aggregate_id = 2",
    )
    psql(
        databases.sead,
        "-c",
        "insert into public.tbl_submission_tracked_entities (submission_id, tracked_entity_type_id, entity_uuid) "
        f"select 1, tracked_entity_type_id, '{recorded}' from public.tbl_tracked_entity_types where entity_type = 'site'",
    )
    psql(databases.sead, "-c", "delete from public.tbl_tracked_entity_types where entity_type = 'unit'")
    psql(databases.sead, "-c", "insert into public.tbl_tracked_entity_types values (100, 'made_up', 'tbl_made_up', 'made_up_uuid')")
    psql(databases.sead, "-c", "update public.tbl_tracked_entity_types set uuid_column_name = 'uuid' where entity_type = 'colour'")
    before = identity_contents(databases.identity)

    expect(
        coverage(databases),
        1,
        "missing_identity: site: 1 [1]",
        "uuid_mismatch: site: 1 [2]",
        f"recorded_uuid_missing: site: 1 [{recorded}]",
        "entity_type_missing: unit (tbl_units.unit_uuid)",
        "entity_type_extra: made_up (tbl_made_up.made_up_uuid)",
        "entity_type_differs: colour (SEAD has tbl_colours.uuid, the entity set has tbl_colours.colour_uuid)",
    )
    assert identity_contents(databases.identity) == before


def test_sead_cannot_be_changed_while_the_backfill_runs(databases: Databases) -> None:
    server = {"host": os.environ["PGHOST"], "port": os.environ.get("PGPORT", "5432"), "user": os.environ.get("PGUSER", "postgres")}
    argv, env = command(databases, "backfill_identities", "--execute")
    insert = "insert into public.tbl_sites values (3, gen_random_uuid())"

    # Holding the identity tables stops the backfill after it has locked the SEAD tables.
    with psycopg.connect(dbname=databases.identity, **server) as blocker:
        blocker.execute("lock table sead_identity.internal_id_allocators in access exclusive mode")
        # The process is killed in the finally block, so a failed assertion does not leave it waiting.
        process = subprocess.Popen(  # pylint: disable=consider-using-with
            argv, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        try:
            locked = "select count(*) from pg_locks where relation = 'public.tbl_sites'::regclass and mode = 'ShareLock' and granted"
            deadline = time.monotonic() + 60
            while psql(databases.sead, "-c", locked) == "0":
                assert process.poll() is None and time.monotonic() < deadline, "The backfill did not lock the SEAD tables"
                time.sleep(0.1)
            for statement in (insert, "delete from public.tbl_submission_tracked_entities"):
                with psycopg.connect(dbname=databases.sead, autocommit=True, **server) as writer:
                    writer.execute("set lock_timeout = '500ms'")
                    with pytest.raises(psycopg.errors.LockNotAvailable):
                        writer.execute(statement)
            blocker.rollback()
            output, _ = process.communicate(timeout=60)
        finally:
            process.kill()

    assert process.returncode == 0, output
    psql(databases.sead, "-c", insert)


def test_a_role_that_can_only_read_can_run_the_coverage_check(databases: Databases, templates: tuple[str, str, str]) -> None:
    reader = templates[2]
    expect(backfill(databases, "--execute"), 0)

    expect(coverage(databases, sead_user=reader), 0, f"user={reader}", "No findings")


def test_coverage_without_a_database_cannot_run(databases: Databases) -> None:
    result = coverage(Databases(databases.sead, "no_such_database"))

    expect(result, 2)
    assert "Could not run" in result.stderr


def test_the_service_binds_id_zero_and_allocates_above_existing_ids(databases: Databases, tmp_path: Path) -> None:
    expect(backfill(databases, "--execute"), 0)
    policy = tmp_path / "identity_policy.yml"
    entry = {"entity_subtype": "shared_metadata", "accept_uuid": False, "auto_confirm": True}
    policy.write_text(
        yaml.safe_dump(
            {
                "defaults": {**entry, "operations": {"bind_existing": False, "allocate_new": False}},
                "entities": {
                    "record_type": {**entry, "operations": {"bind_existing": True, "allocate_new": False}},
                    "site": {**entry, "operations": {"bind_existing": False, "allocate_new": True}},
                },
            }
        ),
        encoding="utf-8",
    )
    env = service_env(databases.sead, databases.identity) | {"IDENTITY_POLICY_FILE": str(policy)}
    port = free_port()
    log_file = tmp_path / "service.log"
    process = start_service(env, port, log_file)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60) as client:
            wait_until_alive(process, client, log_file)
            signal = {"identity_type": "business_key", "identity_value": "name=Zero"}
            response = client.post(
                "/identity/resolve",
                json={
                    "scope_name": "sead://test-backfill",
                    "run_id": uuid.uuid4().hex,
                    "submission_name": "backfill test",
                    "requests": [
                        {"entity_type": "record_type", "primary_signal": signal, "approved_aggregate_id": 0},
                        {"entity_type": "site", "primary_signal": signal},
                    ],
                },
            )
    finally:
        process.terminate()
        process.wait(timeout=30)

    assert response.status_code == 200, response.text
    bound, allocated = response.json()["outcomes"]
    assert (bound["target_id"], bound["tracked_identity_uuid"]) == (0, sead_uuid(databases, "record_type", 0))
    assert allocated["target_id"] == 3
