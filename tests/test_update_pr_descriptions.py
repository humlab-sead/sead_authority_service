"""Tests for how scripts/workflow/update_pr_descriptions.py lists the pull requests of a promotion."""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

MODULE_SPEC = spec_from_file_location(
    "update_pr_descriptions", Path(__file__).resolve().parents[1] / "scripts/workflow/update_pr_descriptions.py"
)
if MODULE_SPEC is None or MODULE_SPEC.loader is None:
    raise RuntimeError("Could not load update_pr_descriptions.py")
update_pr_descriptions = module_from_spec(MODULE_SPEC)
sys.modules["update_pr_descriptions"] = update_pr_descriptions
MODULE_SPEC.loader.exec_module(update_pr_descriptions)

STAGING_PROMOTION = {
    "number": 177,
    "title": "Promote dev to staging",
    "body": "<!-- promotion-pr -->",
    "headRefName": "dev",
    "baseRefName": "staging",
    "baseRefOid": "staging-before",
    "mergeCommit": {"oid": "promotion"},
    "mergedAt": "2026-12-23T09:00:00Z",
}
MAIN_PROMOTION = {"headRefName": "staging", "baseRefName": "main", "baseRefOid": "main-tip"}


def _fake_merged_pull_requests(monkeypatch: pytest.MonkeyPatch, by_base: dict[str, list[dict]]) -> None:
    """Answer `gh pr list --base <branch>` with only the JSON fields asked for, as GitHub does."""

    def run_command(command: list[str], **_: object) -> str:
        fields = command[command.index("--json") + 1].split(",")
        records = by_base.get(command[command.index("--base") + 1], [])
        return json.dumps([{key: value for key, value in record.items() if key in fields} for record in records])

    monkeypatch.setattr(update_pr_descriptions, "run_command", run_command)


def test_staging_to_main_lists_the_changes_carried_by_dev_to_staging_promotions(monkeypatch: pytest.MonkeyPatch) -> None:
    change = {"headRefName": "fix/a", "baseRefName": "dev"}
    _fake_merged_pull_requests(
        monkeypatch,
        {
            "staging": [STAGING_PROMOTION],
            "dev": [
                change | {"number": 176, "mergeCommit": {"oid": "second"}, "mergedAt": "2026-12-22T22:00:00Z"},
                change | {"number": 174, "mergeCommit": {"oid": "first"}, "mergedAt": "2026-12-21T08:00:00Z"},
                change | {"number": 180, "mergeCommit": {"oid": "not-promoted"}, "mergedAt": "2026-12-23T11:00:00Z"},
            ],
        },
    )
    commits = {"main-tip": set(), "staging-before": set(), "promotion": {"first", "second", "promotion"}}
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", commits.get)

    included = update_pr_descriptions.list_included_pull_requests(MAIN_PROMOTION, None)

    assert [record["number"] for record in included] == [174, 176]


def test_promotion_that_cannot_be_expanded_stays_in_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_merged_pull_requests(monkeypatch, {"staging": [STAGING_PROMOTION]})
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", {"main-tip": set()}.get)

    included = update_pr_descriptions.list_included_pull_requests(MAIN_PROMOTION, None)

    assert [record["number"] for record in included] == [177]
