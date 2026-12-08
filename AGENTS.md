# SEAD Authority Service - AI Coding Agent Instructions

## Project Overview

FastAPI-based reconciliation service for SEAD (Strategic Environmental Archaeology Database) implementing the **OpenRefine Reconciliation API**. Core function: match fuzzy text queries to canonical entity identifiers from archaeological/environmental database.

**Key architectural insight**: This is a registry-based plugin system where reconciliation strategies auto-register via decorators and are looked up at runtime by entity type.

## Critical Patterns

### 1. Strategy Registry Pattern
All entity reconciliation strategies **must** be decorated with `@Strategies.register()`:

```python
from src.strategies.strategy import ReconciliationStrategy, Strategies

@Strategies.register(key="site", repository_cls=SiteRepository)
class SiteReconciliationStrategy(ReconciliationStrategy):
    # Implementation
```

**Why**: Strategies auto-register on import. [main.py](main.py#L7) imports `src.strategies` which triggers recursive module loading in [src/strategies/\_\_init\_\_.py](src/strategies/__init__.py) that instantiates all decorated classes.

### 2. Configuration Resolution with ConfigValue
Use `ConfigValue` for lazy config resolution instead of direct lookups:

```python
from src.configuration import ConfigValue

# Lazy resolution with fallback
threshold = ConfigValue("options:auto_accept_threshold", default=0.90).resolve()

# Multi-path fallback (checks each path in order)
model = ConfigValue("llm.ollama.model,llm.model", default="llama3").resolve()
```

**Location**: [src/configuration/resolve.py](src/configuration/resolve.py). Supports colon-separated paths (`options:database:dbname`) and comma-separated fallbacks.

### 3. Database Connections
**Never** create database connections directly. There are two pools:

- `get_identity_connection()` for identity code (the `sead_identity` schema), configured by `options:identity_database`
- `get_connection()` for all other code, configured by `options:database`

```python
from src.configuration import get_connection

async with get_connection() as conn:
    async with conn.cursor() as cur:
        await cur.execute(query, params)
```

Both pools are created once at startup by [src/configuration/setup.py](src/configuration/setup.py) and stored in runtime config. The two settings may name the same database, but both must be set; the identity setting never falls back to the SEAD setting.

### 4. Schema Generation from Templates
Entity schemas are **generated**, not hand-written. To add a new entity:

1. Add entity config to [config/entities.yml](config/entities.yml)
2. Run `make generate-schema` (calls [src/scripts/generate_entity_schema.py](src/scripts/generate_entity_schema.py))
3. Generated SQL appears in [schema/generated/](schema/generated/)

**Do not** edit generated files directly. Edit [schema/templates/](schema/templates/) or [config/entities.yml](config/entities.yml) instead.

## Documentation Vocabulary

- Use plain, concrete language in generated code, comments, docstrings, PR text, and documentation.
- Prefer words that name the actual thing, action, rule, input, output, or result directly.
- Do not treat any word as forbidden, but use abstract or overloaded terms carefully. If a technical term is necessary, define it nearby or pair it with a plain-language explanation.
- Use these terms carefully unless they are established project vocabulary: `evidence`, `boundary`, `framing`, `canonical`, `surface`, `facing`, `slice`, `signal`.
- Prefer explicit wording such as `data`, `result`, `source`, `check`, `validation result`, `limit`, `responsibility`, `allowed range`, `rule`, `purpose`, `reason`, `background`, `request details`, `standard`, `preferred`, `normalized`, `official`, `interface`, `page`, `endpoint`, `entry point`, `used by`, `shown to`, `exposed to`, `part`, `section`, `subset`, `step`, `indicator`, `warning`, `metric`, `status`, `input`, `output`, `error`, and `side effect`.
- Write for a mixed audience: junior developers, maintainers, testers, data managers, researchers, and non-technical stakeholders.
- The closer text is to code or user-visible behavior, the more concrete the vocabulary should be.
- Comments and docstrings should explain behavior, responsibility, assumptions, inputs, outputs, and side effects. Avoid metaphorical or fashion-driven wording when a simpler phrase is equally accurate.
- Write docstrings using concrete behavior-first wording. Prefer direct statements such as `Reads sample rows from a CSV file.`, `Returns validation errors for missing required fields.`, `Uses the site ID to find matching sample groups.`, and `Does not write changes to the database.` Avoid vague wording such as `Ingests artifacts across the import boundary.`, `Resolves canonical entities for downstream consumers.`, and `Emits signals for the review surface.`

## Development Workflows

### Running the Service
```bash
make serve           # Development with auto-reload
make dev-serve       # Start uvicorn + OpenRefine together
make dev-stop        # Stop both services
```

**Port**: 8000 (uvicorn), 3333 (OpenRefine). PIDs written to `uvicorn.pid` and `refine.pid`.

### Testing
```bash
make test            # Run pytest suite
uv run pytest -m integration  # Integration tests only (require DB/Ollama)
uv run pytest -k test_name     # Run specific test
```

**Test markers**: `@pytest.mark.integration`, `@pytest.mark.manual`, `@pytest.mark.debug` (see [pyproject.toml](pyproject.toml#L119)).

### Code Quality
```bash
make lint            # Run tidy + pylint + check-imports
make tidy            # Run black + isort
make check-imports   # Verify no relative imports beyond current package
```

**Import rules**: Ruff enforces `ban-relative-imports = "parents"` (see [pyproject.toml](pyproject.toml#L46)). Use absolute imports from `src.*`.

## Architecture Deep Dive

### Request Flow
```
OpenRefine → POST /reconcile → router.py:reconcile() →
  reconcile.py:reconcile_queries() →
    Strategies.get("site") → SiteReconciliationStrategy →
      SiteRepository.search() → PostgreSQL
```

### SIMS Identity Module (`src/identity/`)

The SEAD Identity Management System (SIMS) is **fully implemented** and live. It provides identity resolution, UUID allocation, and binding lifecycle management for incoming SEAD data submissions.

**Design docs**: [docs/SIMS/](docs/SIMS/) — REQUIREMENTS, CONCEPTUAL_MODEL, DESIGN, DIAGRAMS, OPERATIONS, SHAPE_SHIFTER_TARGET_MODEL_ENTITY_REPORT.

**Implemented modules**:
- `src/identity/types.py` — `StrEnum` types: `IdentityType`, `SubmissionStatus`, `TrackedIdentityState`, `BindingSetState`, `BindingMethod`, `ChangeOutcome`
- `src/identity/models.py` — Pydantic domain models and DTOs: `SourceScope`, `Submission`, `SourceIdentity`, `TrackedIdentity`, `BindingSet`, `Binding`, `ResolutionRequest`, `ResolutionOutcome`, `BindingSetResponse`, `ChangeDetectionRequest`, `ChangeDetectionResult`
- `src/identity/policy.py` — `IdentityPolicy` loads `config/identity_policy.yml`; exposes `get_entity_policy(entity_type)` driving resolve/allocate/auto-confirm behaviour
- `src/identity/repository.py` — Async repositories for all six identity tables, using `get_identity_connection()`
- `src/identity/service.py` — `IdentityService` orchestrates: `get_or_create_scope`, `create_submission`, `resolve_identity`, `bind`, `confirm_binding_set`, `associate_change_request`, `detect_change`, `get_binding_set`, `list_scopes`

**HTTP endpoints** (registered in `main.py` under prefix `/identity`):

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/identity/resolve` | Resolve + bind a batch of source identities |
| `GET` | `/identity/binding-sets/{uuid}` | Get binding set status |
| `POST` | `/identity/binding-sets/{uuid}/confirm` | Confirm a proposed binding set |
| `POST` | `/identity/binding-sets/{uuid}/change-request` | Associate a Sqitch CR name |
| `POST` | `/identity/detect-change` | Content-hash change detection |
| `GET` | `/identity/scopes` | List all known source scopes |

**Entity metadata source of truth**: `sead_standard_model.yml` in the Shape Shifter repo defines per-entity `identity_tracking` and `reconciliation` properties that drive SIMS policy decisions.

**Key identity tracking values**: `tracked` (UUID + PK, aggregate roots), `reconciled` (matched by business key), `derived` (identity from FK references), `child` (inherits parent aggregate identity).

### RAG Hybrid Strategy (New Pattern)
Phase 1 implementation uses embedded MCP server for small-prompt reconciliation:

```python
from src.strategies.rag_hybrid import RAGHybridReconciliationStrategy

class MethodReconciliationStrategy(RAGHybridReconciliationStrategy):
    # Uses MCP search_lookup → 5-10 candidates → LLM validation
```

**Feature flag**: `features.use_mcp_server` in [config/config.yml](config/config.yml#L48). When disabled, falls back to standard fuzzy search.

### Multi-Environment Config
- **Base config**: [config/config.yml](config/config.yml)
- **Entity schemas**: [config/entities.yml](config/entities.yml)
- **LLM prompts**: [config/prompts.yml](config/prompts.yml)
- **Environment vars**: `.env` (loaded via [src/configuration/setup.py](src/configuration/setup.py#L12))

Override config file: `export CONFIG_FILE=./tests/config/config.yml`

## Common Gotchas

1. **Strategy not found**: Ensure strategy file is in `src/strategies/` and decorated with `@Strategies.register()`. Import errors are printed to console during startup but don't fail startup.

2. **Config not available**: Call `await setup_config_store()` before accessing config. FastAPI does this in [main.py](main.py#L20) startup event.

3. **Schema changes ignored**: Run `make generate-schema` after editing [config/entities.yml](config/entities.yml). The `--force` flag overwrites existing files.

4. **Test isolation**: Use fixtures from [tests/conftest.py](tests/conftest.py). `MockConfigProvider` prevents tests from hitting real database.

5. **LLM provider setup**: Ollama/OpenAI providers lazy-load config. See [src/llm/providers/](src/llm/providers/) for provider-specific settings.

## Git Commit Conventions

This project uses [Conventional Commits](https://www.conventionalcommits.org/) with **semantic-release** for automated versioning. AI agents making commits must follow this format:

```
<type>[optional scope]: <description>
```

### Release-Triggering Types
- **feat**: New feature → **MINOR** release (1.2.0)
- **fix**: Bug fix → **PATCH** release (1.2.1)
- **refactor/perf/style**: Code improvements → **PATCH** release
- **docs**: Documentation → **PATCH** if scope is README
- **test/build/ci/chore**: No release

### Breaking Changes
Add `!` after type/scope or `BREAKING CHANGE:` in footer → **MAJOR** release (2.0.0):
```bash
feat(api)!: change response format for validation errors
```

### Common Scopes
`core`, `config`, `api`, `cache`, `loaders`, `tests`, `deps`

### Examples
```bash
feat(cache): implement hash-based cache invalidation
fix(validation): prevent null pointer in entity resolution
refactor(core): simplify dependency resolution logic
docs(README): update installation instructions
test(loaders): add comprehensive UCanAccessSqlLoader tests
```

**Rules**: Use imperative mood, lowercase description, no trailing period, keep under 72 chars.

## Key Files Reference

- [main.py](main.py) - FastAPI app entry point, imports strategies
- [src/api/router.py](src/api/router.py) - All HTTP endpoints
- [src/reconcile.py](src/reconcile.py) - Core reconciliation logic
- [src/strategies/strategy.py](src/strategies/strategy.py) - Base strategy class and registry
- [src/configuration/](src/configuration/) - Config provider pattern
- [src/identity/](src/identity/) - SIMS identity module (fully implemented)
- [src/api/identity_router.py](src/api/identity_router.py) - SIMS HTTP endpoints (prefix `/identity`)
- [config/entities.yml](config/entities.yml) - Entity definitions (source of truth)
- [docs/SIMS/](docs/SIMS/) - SIMS design documentation
- [Makefile](Makefile) - All developer commands

## Podman Deployment

Rootless Podman deployment bundle:
- **Runtime commands**: `cd deployment/container && make help` (see [deployment/container/README.md](deployment/container/README.md))
- **Developer image build**: `cd deployment/container && make -f Makefile.dev build`; publish dev tags with
  `make -f Makefile.dev push`
- **Staging and production**: Pull published GHCR tags (`staging`, a version tag, or `latest`)

Image publication:
- Pushes to `staging` publish `ghcr.io/humlab-sead/sead_authority_service:staging`.
- A semantic-release release on `main` publishes the release tag (for example `v1.7.0`) and `latest`.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships. The graph is built locally and is not committed: graphify-out/ is in `.gitignore`. graphify is a uv tool (`~/.local/bin/graphify`), not part of the project `.venv`.

When the user types `/graphify`, invoke the `skill` tool with `skill: "graphify"` before doing anything else.

How the graph is kept current:
- graphify git hooks (installed by `make install-graphify`) rebuild the code part of the graph in the background after each commit, checkout, merge and rebase. The rebuild is AST-only and makes no LLM calls; its log is `~/.cache/graphify-rebuild.log`.
- `make update-graphify` rebuilds the code graph and graphify-out/wiki/ on demand. `make graphify-wiki` rebuilds only the wiki (local, about a second, no LLM).
- `make status` shows whether the graph, the LLM-based results, the community names or the wiki need a rebuild, and lists the command for each action needed.
- `make semantic-graphify` adds the LLM-based results (documents and community names). Run it only when the user asks.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If a name matches several nodes, graphify lists them; retry with `path/to/file.py::Symbol`. If `graphify path` finds no directed path, retry with `--undirected`.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing. It is not rebuilt by the git hooks, so it can lag behind recent commits.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- Before your first graph query in a session, check that the graph is usable:
  - If `graphify hook status` reports a hook as `not installed`, tell the user and suggest `make install-graphify`. Do not install hooks yourself.
  - If graphify-out/graph.json is missing, or older than the latest commit (compare its modification time with `git log -1 --format=%ct`), run `GRAPHIFY_VIZ_NODE_LIMIT=0 graphify update .` first, and mention it to the user.
- Do not run `graphify update` after every edit; the hooks do that at commit time. Run `GRAPHIFY_VIZ_NODE_LIMIT=0 graphify update .` only when you changed code in this session and need to query the graph again before the change is committed. The variable blocks graph.html, which this project does not use.
- Treat the graph as a navigation aid, not the source of truth. If it conflicts with source or tests, trust the source.

## Pull Requests

- Changes under `scripts/`, `src/`, `tests/`, `config/`, `schema/`, `deployment/`, `main.py` or `.github/workflows/` must reach `dev` through a pull request. `scripts/ci/verify_promotion_provenance.sh` fails the `dev` into `staging` promotion when such a commit has no pull request of its own.
- Use `scripts/workflow/create_change_pr.py` to commit named paths to a new branch and open the pull request. Pass one `--path` per file and start from `dev`.

## rtk (Token Optimization)

Prefix shell commands with `rtk` to compress output and reduce token usage (saves 60–90%). Examples: `rtk uv run pytest`, `rtk make test`, `rtk git log -10`. Use `rtk gain` for analytics and `rtk proxy <cmd>` for raw output.
