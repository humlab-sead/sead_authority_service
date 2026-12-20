# SEAD Authority Service - Testing Guide

## Purpose

This guide describes how the SEAD Authority Service is tested: what test levels exist, what each level covers, how to run tests, and what is expected before merging. For local environment setup see [DEVELOPMENT.md](DEVELOPMENT.md). For runtime and deployment see [OPERATIONS.md](OPERATIONS.md).

---

## Testing Goals

- Catch regressions in reconciliation query logic, result ranking, and response formatting.
- Validate that reconciliation strategy auto-registration works correctly and that each registered strategy resolves against its expected entity type.
- Ensure the SIMS identity module (resolve, bind, confirm, change-detect) handles lifecycle state correctly.
- Confirm API routes produce correct OpenRefine-compatible responses and error formats.
- Prevent `ConfigValue` resolution failures and `get_connection()` misuse from reaching production.

---

## Test Levels and Responsibilities

### Core module tests (`tests/`)

Unit tests for the service's internal modules. These run without a database or running service. Located in `tests/` and its subdirectories.

| Directory | What it covers |
|-----------|---------------|
| `tests/` | Reconciliation, suggest, preview, metadata, and utility orchestration |
| `tests/api/` | Router request/response handling, Pydantic model validation |
| `tests/strategies/` | Per-entity strategy behaviour, registry lookup, query building |
| `tests/identity/` | SIMS models, policy, service, and API endpoint tests |
| `tests/configuration/` | Config loading, `ConfigValue` resolution, env var handling |
| `tests/llm/` | LLM provider abstraction and prompt formatting |
| `tests/mcp/` | MCP server search_lookup tool |
| `tests/geonames/` | GeoNames module |

### Integration tests (`tests/integration/`)

Marked `integration` and excluded from the standard test run. These require a live PostgreSQL database and optionally Ollama.

Currently covers:
- `test_reconcile_integration.py` — end-to-end reconciliation against a real SEAD database
- `tests/identity/test_service_integration.py` — SIMS service against a live database
- `tests/identity/test_reconciliation_contract_integration.py` — site match/readiness, candidate verification, and approved-ID binding lifecycle checks

Run database integration tests only against the helper-owned disposable database. The identity test fixture requires both the SEAD and the identity database settings to be `127.0.0.1:55432/sead_staging` and skips otherwise; never point these tests at staging or production. The reconciliation contract tests check the installed `authority.fuzzy_site(text,integer)` function and use a transaction savepoint to test readiness when that function is temporarily renamed.

`tests/identity/test_two_instances_integration.py` runs two service processes with separate SEAD databases and one identity database. It creates and drops its own databases, so it needs an empty disposable server, not the helper database:

```bash
podman run --rm -d --name sead-identity-two-db -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55440:5432 docker.io/postgis/postgis:18-3.6
IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest tests/identity/test_two_instances_integration.py -v
podman stop sead-identity-two-db
```

`tests/identity/test_backfill_integration.py` tests the identity backfill and coverage check. It builds its own SEAD and identity databases, prepares the SEAD database with `tests/identity/sql/make_state_s.sql`, and starts the service for one case. It uses the same kind of empty disposable server, and refuses a host that is not a loopback address:

```bash
podman run --rm -d --name sead-identity-backfill -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55440:5432 docker.io/postgis/postgis:18-3.6
IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest -o addopts='' -q tests/identity/test_backfill_integration.py
podman stop sead-identity-backfill
```

Create the source dump and local Podman database with the procedure in [DEVELOPMENT.md](DEVELOPMENT.md#disposable-database-for-integration-tests).

### Manual testing

Tests requiring specific external setup (OpenRefine running, specific seed data) are marked `manual` and excluded from all automated runs. Run locally only when verifying a specific integration scenario.

---

## Test Environment

- Python tests: run via `uv run` to use the project `.venv/`. No database needed unless the test is marked `integration`.
- `asyncio_mode = "auto"` is set in `pyproject.toml` — `@pytest.mark.asyncio` is accepted but not required on individual async tests.
- The directories `tests/integration/` and `tests/manual/` are excluded from pytest's default discovery via `norecursedirs` in `pyproject.toml`. Integration tests must be invoked explicitly.
- For integration tests: set `SIMS_INTEGRATION_DB=1`, configure the SEAD and identity database variables for the fixture's loopback target, and provide credentials through the local environment. The helper database must have the SIMS schema, `pg_trgm`, and the generated `authority.fuzzy_site(text,integer)` function installed.

### pytest markers

| Marker | Meaning | Run in CI? |
|--------|---------|-----------|
| `integration` | Hits real PostgreSQL or Ollama | No |
| `manual` | Requires manual environment setup | No |
| `debug` | Debugging helpers, not assertions | No |
| `identity` | SIMS identity module tests | Yes (no DB required) |

---

## Test Data, Fixtures, and Mocking Strategy

- **`tests/config/config.yml`**: override config used in tests — points to mock or in-memory resources instead of production databases.
- **`tests/conftest.py`**: session-scoped logging setup; `MockConfigProvider` for config isolation; `MockRow` for simulating psycopg row responses without a real connection.
- **`tests/identity/conftest.py`**: identity-specific fixtures covering mock repositories and pre-built domain objects.
- **Mocking strategy**: tests mock at the service boundary. Repositories that call the database receive `AsyncMock` patches. Pure logic (models, policy, config resolution) is tested directly without mocking.
- **`MockConfigProvider`**: prevents tests from triggering `setup_config_store()` and avoids any real DB connection being opened.
- Do not add `print` statements or debug logging to tests. Use `pytest -s` locally to see stdout when debugging.

---

## Test Execution Commands

```bash
# Full standard test suite (excludes integration and manual)
make test
uv run pytest tests -v

# Single test or test file
uv run pytest tests/test_reconcile.py -v -s
uv run pytest tests/strategies/test_registry.py::test_name -v

# Integration tests only (requires DB)
uv run pytest -m integration

# Reconciliation contract checks (helper-owned disposable DB only)
SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_reconciliation_contract_integration.py -k 'site_match or candidate or readiness'
SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_reconciliation_contract_integration.py tests/identity/test_service_integration.py -k 'approved or binding_state or materialized'

# Skip all external tests explicitly
uv run pytest tests -v -m "not integration and not manual and not debug"

# With coverage report
make test-coverage         # outputs HTML to htmlcov/
```

---

## Validation Before Merge

Before opening a pull request:

1. Run the full standard test suite:
   ```bash
   make test
   ```

2. Format and lint:
   ```bash
   make tidy && make lint
   ```

3. For changes to reconciliation query logic, strategy registration, or the SIMS service layer: run the relevant strategy and identity test directories explicitly and confirm no regressions.

4. Add or update tests for any bug fixed or feature added. Regression tests should be narrow and tied to the specific broken input or entity type.

5. If a new reconciliation strategy is added: add a corresponding test in `tests/strategies/` that verifies registration and a basic query response structure.

---

## CI Test Execution

The `.github/workflows/build.yml` workflow runs the test and lint job
before building and publishing a Podman image to GHCR:

```
Run tests (uv run pytest --verbose)
Run linter (uv run ruff check src/ tests/)
  ↓ (only if both pass)
Build and push Podman image to GHCR
```

It publishes `staging` on pushes to `staging`, and the release tag plus
`latest` when `.github/workflows/release.yml` calls it after a successful
semantic-release run on `main`. Integration tests are excluded from CI
automatically (via `norecursedirs` in `pyproject.toml`). Only the standard unit
test suite runs in CI.

The `release.yml` workflow runs semantic-release on `main` pushes. A failed
test or lint job stops image publication for that release, but it does not undo
the source release or tag. Passing tests before merge therefore remains the
contributor's responsibility.

---

## Troubleshooting

**Strategy tests fail with `KeyError` on registry lookup:**
Strategy registration happens at import time via `@Strategies.register(...)`. If a strategy module is not imported, it is not registered. In tests, import the strategy explicitly or ensure `src.strategies` is imported.

**`ConfigValue` raises outside application context:**
Use `MockConfigProvider` from `tests/conftest.py` to inject config values without initialising `ConfigStore`. See existing identity and strategy tests for usage patterns.

**Async test failures (`Event loop is closed`):**
`asyncio_mode = "auto"` is active. Mismatched fixture scopes cause this — ensure async fixtures use the same scope as the test function.

**Integration tests fail with connection errors:**
Verify `.env` credentials and that the database host is reachable from your machine. Confirm `pg_trgm` is installed: `CREATE EXTENSION IF NOT EXISTS pg_trgm;`.

**pytest collects no tests:**
Confirm test files match `test_*.py` and test functions match `test_*`. The `tests/integration/` and `tests/manual/` directories are excluded by default — pass them explicitly if you want to run them.

---

## Related Documents

- [DEVELOPMENT.md](DEVELOPMENT.md) — local setup, commands, and contributor workflow
- [DESIGN.md](DESIGN.md) — architecture, component responsibilities, and design decisions
- [OPERATIONS.md](OPERATIONS.md) — environments, deployment, CI/CD, and rollback
- [SIMS documentation](SIMS/) — identity module design and requirements
