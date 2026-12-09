"""Tests two service instances that have separate SEAD databases and one identity database.

Each instance is a real `uvicorn main:app` process. The tests create and drop databases and the
`sead_authority` and `sead_read` roles. Run them only against a disposable PostgreSQL server that
accepts local connections without a password:

    IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres \
        uv run pytest tests/identity/test_two_instances_integration.py

The cases share the databases and instances. `test_bindings_survive_a_rebuild_of_the_sead_database`
drops instance A's SEAD database, so it is the last case that uses the instances.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
STARTUP_TIMEOUT_SECONDS = 90

pytestmark = pytest.mark.skipif(
    os.environ.get("IDENTITY_SQL_INTEGRATION") != "1" or os.environ.get("PGHOST") not in ("127.0.0.1", "localhost"),
    reason="Set IDENTITY_SQL_INTEGRATION=1 and PGHOST to a disposable local PostgreSQL server to run",
)

FUZZY_SITE_STUB = """
create schema if not exists authority;
create or replace function authority.fuzzy_site(text, integer)
returns table (site_id integer, label text, name_sim double precision)
language sql as 'select null::integer, null::text, null::double precision where false';
"""


def psql(database: str, *args: str) -> str:
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-d", database, *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def identity_row_counts(database: str) -> dict[str, int]:
    """Returns the number of rows in every table of the `sead_identity` schema."""
    tables = psql(database, "-c", "select tablename from pg_tables where schemaname = 'sead_identity' order by 1").splitlines()
    return {table: int(psql(database, "-c", f"select count(*) from sead_identity.{table}")) for table in tables}


def install(database: str, identity_sql: Path, with_match_function: bool) -> None:
    psql(database, "-f", str(identity_sql))
    psql(database, "-c", "insert into sead_identity.internal_id_allocators (entity_type, next_internal_id) values ('site', 1000)")
    if with_match_function:
        psql(database, "-c", FUZZY_SITE_STUB)


def free_port() -> int:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def service_env(sead_database: str, identity_database: str) -> dict[str, str]:
    """Environment for one service process.

    All ten database variables are set, so that a local `.env` file cannot supply a database target.
    """
    env = {key: value for key, value in os.environ.items() if not key.startswith(("SEAD_AUTHORITY_", "PG"))}
    env.update({"CONFIG_FILE": "config/config.yml", "ENV_FILE": os.devnull})
    for prefix, database in (
        ("SEAD_AUTHORITY_OPTIONS_DATABASE", sead_database),
        ("SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE", identity_database),
    ):
        env.update(
            {
                f"{prefix}_HOST": os.environ["PGHOST"],
                f"{prefix}_PORT": os.environ.get("PGPORT", "5432"),
                f"{prefix}_DBNAME": database,
                f"{prefix}_USER": os.environ.get("PGUSER", "postgres"),
                f"{prefix}_PASSWORD": "",
            }
        )
    return env


def start_service(env: dict[str, str], port: int, log_file: Path) -> subprocess.Popen:
    command = [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)]
    with log_file.open("w", encoding="utf-8") as log:
        return subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)


def wait_until_alive(process: subprocess.Popen, client: httpx.Client, log_file: Path) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        assert process.poll() is None, log_file.read_text(encoding="utf-8")
        try:
            if client.get("/is_alive").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    pytest.fail(f"Service did not start:\n{log_file.read_text(encoding='utf-8')}")


@dataclass
class Setup:
    sead_a: str
    sead_b: str
    identity: str
    sead_identity_counts: dict[str, dict[str, int]]
    a: httpx.Client
    b: httpx.Client
    scope_name: str


@pytest.fixture(name="setup", scope="module")
def fixture_setup(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Setup]:
    """Creates the three databases and starts instances A and B."""
    tmp_path = tmp_path_factory.mktemp("two_instances")
    identity_sql = tmp_path / "sead_identity.sql"
    bundle = subprocess.run([str(ROOT / "schema" / "build_identity_sql.sh")], check=True, capture_output=True, text=True).stdout
    identity_sql.write_text(bundle, encoding="utf-8")

    suffix = uuid.uuid4().hex[:10]
    sead_a, sead_b, identity = (f"{name}_{suffix}" for name in ("sead_a", "sead_b", "identity"))
    processes: list[subprocess.Popen] = []
    clients: list[httpx.Client] = []
    try:
        for role in ("sead_read", "sead_authority"):
            if not psql("postgres", "-c", f"select 1 from pg_roles where rolname = '{role}'"):
                psql("postgres", "-c", f"create role {role}")
        # Every database has the same first site ID, so two instances that allocated from
        # their own SEAD databases would return the same IDs.
        for database in (sead_a, sead_b, identity):
            psql("postgres", "-c", f"create database {database}")
            install(database, identity_sql, with_match_function=database != identity)
        sead_identity_counts = {database: identity_row_counts(database) for database in (sead_a, sead_b)}

        for name, sead_database in (("a", sead_a), ("b", sead_b)):
            port = free_port()
            log_file = tmp_path / f"instance_{name}.log"
            processes.append(start_service(service_env(sead_database, identity), port, log_file))
            clients.append(httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60))
            wait_until_alive(processes[-1], clients[-1], log_file)

        yield Setup(
            sead_a=sead_a,
            sead_b=sead_b,
            identity=identity,
            sead_identity_counts=sead_identity_counts,
            a=clients[0],
            b=clients[1],
            scope_name=f"sead://test-two-instances/{suffix}",
        )
    finally:
        for client in clients:
            client.close()
        for process in processes:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for database in (sead_a, sead_b, identity):
            psql("postgres", "-c", f"drop database if exists {database} with (force)")


def resolve(client: httpx.Client, scope_name: str, key: str) -> dict:
    """Resolves one site by business key, in a batch with its own run ID."""
    response = client.post(
        "/identity/resolve",
        json={
            "scope_name": scope_name,
            "run_id": uuid.uuid4().hex,
            "submission_name": "two instances test",
            "requests": [{"entity_type": "site", "primary_signal": {"identity_type": "business_key", "identity_value": key}}],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_binding_made_through_one_instance_is_returned_by_the_other(setup: Setup) -> None:
    first = resolve(setup.a, setup.scope_name, "site_name=Shared")
    second = resolve(setup.b, setup.scope_name, "site_name=Shared")

    [created], [found] = first["outcomes"], second["outcomes"]
    assert found["outcome"] == "matched"
    assert created["target_id"] is not None
    assert (found["target_id"], found["tracked_identity_uuid"]) == (created["target_id"], created["tracked_identity_uuid"])

    binding_set_uuid = first["binding_set"]["binding_set_uuid"]
    response = setup.b.get(f"/identity/binding-sets/{binding_set_uuid}")
    assert response.status_code == 200, response.text
    assert response.json()["binding_set_uuid"] == binding_set_uuid


def test_concurrent_allocations_from_both_instances_are_distinct(setup: Setup) -> None:
    resolve(setup.a, setup.scope_name, "site_name=Creates the scope first")
    instances = [setup.a, setup.b]

    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(
            executor.map(lambda i: resolve(instances[i % 2], setup.scope_name, f"site_name=Concurrent {i}"), range(60)),
        )

    outcomes = [result["outcomes"][0] for result in results]
    assert {outcome["outcome"] for outcome in outcomes} == {"new"}
    assert len({outcome["target_id"] for outcome in outcomes}) == 60


def test_identity_requests_leave_the_sead_databases_unchanged_and_reconciliation_reads_them(setup: Setup) -> None:
    identity_before = identity_row_counts(setup.identity)
    resolve(setup.a, setup.scope_name, "site_name=Separation A")
    resolve(setup.b, setup.scope_name, "site_name=Separation B")

    assert identity_row_counts(setup.identity)["tracked_identities"] == identity_before["tracked_identities"] + 2
    for database, counts in setup.sead_identity_counts.items():
        assert identity_row_counts(database) == counts

    def ready(client: httpx.Client) -> bool:
        response = client.get("/reconcile/readiness", params={"type": "site"})
        assert response.status_code == 200, response.text
        return response.json()["ready"]

    assert (ready(setup.a), ready(setup.b)) == (True, True)
    psql(setup.sead_b, "-c", "drop function authority.fuzzy_site(text, integer)")
    try:
        assert (ready(setup.a), ready(setup.b)) == (True, False)
    finally:
        psql(setup.sead_b, "-c", FUZZY_SITE_STUB)


def test_seeding_checks_the_identity_database(setup: Setup) -> None:
    def verify() -> subprocess.CompletedProcess:
        command = [sys.executable, "scripts/seed_identity_scopes.py", "--verify"]
        env = service_env(setup.sead_a, setup.identity)
        return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    complete = verify()
    assert complete.returncode == 0, complete.stdout + complete.stderr

    # The SEAD database keeps all well-known scopes, so reading it would still succeed.
    psql(setup.identity, "-c", "delete from sead_identity.source_scopes where scope_name = 'sead://migration'")
    missing = verify()

    assert missing.returncode == 1, missing.stdout + missing.stderr
    assert "MISSING: sead://migration" in missing.stdout + missing.stderr


def test_bindings_survive_a_rebuild_of_the_sead_database(setup: Setup) -> None:
    [before] = resolve(setup.a, setup.scope_name, "site_name=Before rebuild")["outcomes"]

    psql("postgres", "-c", f"drop database {setup.sead_a} with (force)")
    psql("postgres", "-c", f"create database {setup.sead_a}")
    [after] = resolve(setup.a, setup.scope_name, "site_name=Before rebuild")["outcomes"]

    assert after["outcome"] == "matched"
    assert (after["target_id"], after["tracked_identity_uuid"]) == (before["target_id"], before["tracked_identity_uuid"])


@pytest.mark.parametrize(
    "identity_settings, expected_message",
    [
        ({"HOST": "", "PORT": "", "DBNAME": "", "USER": ""}, "'options:identity_database' has no value for"),
        ({"PORT": "1"}, "Could not connect to identity database"),
    ],
    ids=["missing", "unreachable"],
)
def test_the_service_does_not_start_without_a_usable_identity_database(
    setup: Setup, tmp_path: Path, identity_settings: dict[str, str], expected_message: str
) -> None:
    env = service_env(setup.sead_b, setup.identity)
    env.update({f"SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_{field}": value for field, value in identity_settings.items()})
    log_file = tmp_path / "instance.log"

    process = start_service(env, free_port(), log_file)
    try:
        return_code = process.wait(timeout=STARTUP_TIMEOUT_SECONDS)
    finally:
        process.kill()

    log = log_file.read_text(encoding="utf-8")
    assert return_code != 0, log
    assert expected_message in log
