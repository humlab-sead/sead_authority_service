# Plan: Align the AI coding instructions with Shape Shifter

Status: proposed. Nothing in this plan has been implemented.

## Goal

Make the AI coding instructions in this repository correct, and give them a setup that corresponds to the one in `sead_shape_shifter`: one source for shared rules, rules generated for Claude Code, automatic checks, and less duplicated text.

"Corresponding" means the same structure and safeguards. It does not mean copying Shape Shifter's rules, which describe different code.

## Reference setup

The reference is `sead_shape_shifter` `dev` after pull requests 824 to 826, **plus changes that are not yet committed there**: the layer import check, the graphify hook fixes and the `audit-agent-instructions` skill. Merge those first, or check them again before copying.

## Audit scope

Audited on 2026-11-26 on `dev` (`64e4e79`), without fetching from GitHub. The only local changes were three proposal documents, which are not instruction files.

- Read in full: `AGENTS.md`, `.claude/settings.json`, `.codex/hooks.json`, and the `python` and `coding-practices` rules.
- Sampled: `.github/copilot-instructions.md`, `writing-style`, the other rules' file patterns, the `.codex/skills/` copies, the Makefile and the workflows.
- Compared by file hash only: most files that also exist in the other SEAD repositories.
- Not reviewed: the content of most skills and document rules.

There is no instruction check to run. `uv run --no-sync ruff check src tests main.py --no-fix` and `scripts/check_imports.py` passed.

## Keep

- `CLAUDE.md` is a symlink to `AGENTS.md`, and `.claude/skills` links to `.agents/skills`.
- The architecture rules carry project knowledge: the strategy registry, `ConfigValue`, pooled connections and generated schemas.
- The pull request rule names the protected paths and the script that checks them.
- The graph is local and ignored by Git, with a freshness check before use.

## Findings

Most costly first. All are confirmed unless marked otherwise.

| # | Finding | Cost or failure |
|---|---|---|
| F1 | The connection example in `AGENTS.md` uses `async with await get_connection()`. Running it raises `TypeError`, because `get_connection()` is an async context manager (`src/configuration/setup.py:99`). Both `AGENTS.md` and `.github/copilot-instructions.md` also describe a single connection created at startup; the code uses a connection pool. | An agent that follows the example writes code that fails. |
| F2 | The RAG example imports `RAGHybridReconciliationStrategy` from `src.strategies.rag_hybrid`. Running it raises `ImportError`: that package's `__init__.py` is empty, and the class is in `rag_hybrid_strategy.py`. | Same as F1. |
| F3 | `make install-graphify` runs `graphify vscode install` and `graphify codex install`. In the installed graphify (read in `install.py`), these replace or append a graphify section in `.github/copilot-instructions.md` and `AGENTS.md`. `AGENTS.md` suggests this target when a hook is missing. | Following the guide can overwrite hand-written graphify rules. |
| F4 | `make lint` runs `tidy`, `pylint` and `ruff-lint`. `AGENTS.md` says it runs `check-imports` too. It also says `make check-imports` checks relative imports; the script checks modules imported through several paths. Ruff enforces the relative import rule. | An agent believes a check ran when it did not. |
| F5 | Several line links in `AGENTS.md` point at unrelated lines. For example, `config/config.yml#L48` is not the `use_mcp_server` flag (line 342), and `pyproject.toml#L46` is not `ban-relative-imports` (line 56). | Agents read the wrong part of a file. |
| F6 | `.codex/skills/` holds five copies of skills that differ from `.agents/skills/`. Four tracked symlinks and one Markdown link in them point at `.github/skills/`, which does not exist. It also holds a committed graphify skill, version 0.9.48. Unverified: whether Codex lists both copies of a skill. | Two definitions of the same task, one of them broken. |
| F7 | Claude Code gets no path rules: there is no `.claude/rules/`. `writing-style`, `diagrams`, `phase-plan` and `github-workflow` have no `applyTo` pattern. There is no rule for writing Python tests: `testing.instructions.md` matches only `docs/TESTING.md`. | Rules that exist are not loaded when relevant. |
| F8 | No workflow runs on pull requests. `build.yml` runs pytest and Ruff when building an image (on pushes to `staging`, on manual runs and when the release workflow calls it). The pull request rule for protected paths is checked by the promotion script, not by CI. | Broken rules are found late. |
| F9 | `src/mcp/server.py:31` and `src/scripts/populate_embeddings.py:159` connect to the database directly, although the guide says never to. Unverified: whether these are intended exceptions. | An agent cannot tell whether to copy or avoid this code. |
| F10 | `.github/copilot-instructions.md` (5.7 KB) repeats rules, commands and the graphify section already in `AGENTS.md` (16.1 KB). | More context, and two copies to keep equal. The F1 error is in both. |
| F11 | The graph-first rule applies to every codebase question. The vocabulary lists appear in both `AGENTS.md` and `writing-style`, without saying which word replaces which. | Wasted work on simple tasks, and guidance that is hard to apply. |
| F12 | `.codex/hooks.json` and `.claude/settings.json` call `graphify` without a fallback. `make install-graphify-hooks` leaves the merge driver Git settings behind, and this clone reports it as partially registered. This clone's graphify hooks are also reported as out of date. | Hooks fail where graphify is not on `PATH`; confusing hook status. |

## Work

Each step is one pull request into `dev`, in this order. Steps that touch `scripts/`, `src/`, `tests/` or `.github/workflows/` must go through a pull request.

### Step 1: Correct wrong guidance (F1–F5)

- [ ] Fix the connection example and the "singleton" wording in `AGENTS.md` and the Copilot file.
- [ ] Fix or remove the RAG example. Prefer correcting the import path in the text; do not change code only to make the example work.
- [ ] Remove `graphify vscode install` and `graphify codex install` from `install-graphify`, with a comment explaining why. Keep `.codex/hooks.json` committed.
- [ ] Correct the `make lint` and `make check-imports` descriptions. Decision D1 covers changing `make lint` instead.
- [ ] Replace line links with file links and symbol names.

Done when: both corrected examples import and run up to the point where a database is needed, and every command described in `AGENTS.md` matches the Makefile.

### Step 2: One source for each rule (F6, F10, F11)

- [ ] Compare each `.codex/skills/` copy with its `.agents/skills/` version. Move any text worth keeping, then remove the copies and broken links. First confirm that the Codex version in use reads `.agents/skills/`.
- [ ] Decide whether the committed graphify skill is still needed (D2).
- [ ] Reduce `.github/copilot-instructions.md` to a pointer to `AGENTS.md`, as Shape Shifter does. First move any rule found only in the Copilot file into `AGENTS.md`.
- [ ] Shorten the graphify section: keep the narrowed query rule with its exceptions, the freshness check and the limits on what agents may run. Move rebuild and lookup details to a new `tooling.instructions.md`.
- [ ] Keep the wording principles and docstring examples in `AGENTS.md`. Replace both word lists with Shape Shifter's replacement table in `writing-style`.

Done when: each shared rule appears in one file, and no tracked symlink or instruction link is broken.

### Step 3: Generate and check rules (F7)

- [ ] Copy `scripts/dev/sync_claude_rules.py` and `scripts/ci/check_instruction_references.py`, with their tests if any exist. Empty the reference checker's `EXAMPLES` list and add only entries this repository needs. Search both scripts for other Shape Shifter paths.
- [ ] Give `writing-style` (`**/*.md,**/*.py`), `diagrams` and `phase-plan` an `applyTo` pattern. Leave `github-workflow` as a task rule and point to it from `AGENTS.md`.
- [ ] Write `test-writing.instructions.md` for `tests/**` from this repository's fixtures and markers. Do not copy Shape Shifter's.
- [ ] Correct the `python` rule: its description names `ingesters`, tests and API/Core limits, while it matches only `src/**/*`.
- [ ] Add `make claude-rules`, `check-claude-rules` and `check-instruction-refs`, add both checks to `make lint` and pre-commit, and add both workflows for pull requests.
- [ ] Add `.claude/` to `.graphifyignore`, so generated copies do not enter the graph.

Context cost: Claude Code will start loading `coding-practices` (0.7 KB) for every file, and `writing-style` (about 3.6 KB now) for Markdown and Python files.

Done when: both checks pass locally and on a pull request, and a Claude Code session that reads a file in `src/` loads the expected rules.

### Step 4: Enforce important rules (F8, F9)

- [ ] Decide which connections in F9 are exceptions. List them in the guide, or open an issue to change the code.
- [ ] Add a check for the costliest rule that code can test. Candidate: a standard-library script that rejects direct `psycopg` connection calls outside the listed files, following the pattern of Shape Shifter's `check_layer_imports.py`. Write its tests first and run it from pre-commit, `make lint` and a pull request workflow.
- [ ] Decide whether pull requests should run pytest and Ruff (D3) and the promotion provenance check.

Done when: a deliberately added violation fails on a test branch.

### Step 5: Hooks and audit skill (F12)

- [ ] Give both agent hook commands Shape Shifter's fallback form, which exits successfully when graphify is missing. Keep `hook-check` for Codex: graphify makes it do nothing on purpose.
- [ ] Add the two `git config --unset merge.graphify.*` lines to `install-graphify-hooks`, and test the target in a temporary repository.
- [ ] Ask each developer to run `make install-graphify-hooks` to refresh outdated hooks.
- [ ] Add the `audit-agent-instructions` skill (D4). First fix its inventory command, which prints shell errors for broken symlinks.

## Shared files that have drifted

These files exist in both repositories with different content: `create-change-pr`, `create-phase-plan`, `create-phase-task-plan`, `create-proposal`, `move-proposal`, `review-coding-model-strategy`, `pr-description-instructions.md`, `promotion_pr_template.md`, and most shared files in `.github/instructions/`.

Do not overwrite them. Compare each one and port only changes that apply here. One known candidate is Shape Shifter's recent limit on details that go stale in pull request descriptions.

## Not planned

- Custom agents in `.github/agents/`. This repository has none, and no finding calls for them. It already has a single `review-pr` definition.
- A layer import check like Shape Shifter's. This repository has no matching two-layer rule.
- `RTK.md`, unless the short rtk section in `AGENTS.md` proves insufficient.

## Decisions needed

| ID | Question | Recommendation |
|---|---|---|
| D1 | Should `make lint` run `check-imports`, or should the text change? | Add it to `make lint`; it passes today. |
| D2 | Keep the committed Codex graphify skill? | Remove it if graphify can install it for each user. Unverified. |
| D3 | Run pytest and Ruff on pull requests? | Yes for Ruff. For pytest, first confirm the suite runs without a database or other services. |
| D4 | Copy the audit skill here, or install it as a personal skill? | A personal skill avoids three copies that can drift, but only its owner gets it. |

## Risks

- Removing the Copilot text can hide a rule from Copilot if it does not load `AGENTS.md` in some session type. Check one Copilot session after Step 2.
- Copied scripts can drift from Shape Shifter. Note their source in each file.
