"""Compares an identity policy with the identity entity set.

The policy is read from a policy file or from a running service. Neither needs a database.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from src.identity.policy import IdentityPolicy
from src.identity_backfill.checks import Finding
from src.identity_backfill.entity_set import EntitySet

REPOSITORY_POLICY_PATH = Path(__file__).resolve().parents[2] / "config" / "identity_policy.yml"

# Types that the cutover lets SIMS create, but not bind to an existing row.
CREATE_ONLY_TYPES = frozenset({"sample_group", "sample", "dataset", "submission"})

HTTP_TIMEOUT_SECONDS = 10.0


class Operations(NamedTuple):
    """The SIMS operations that a policy turns on for one entity type."""

    bind_existing: bool
    allocate_new: bool

    def enabled(self) -> list[str]:
        """Returns the names of the operations that are on."""
        return [name for name, on in (("bind_existing", self.bind_existing), ("allocate_new", self.allocate_new)) if on]

    def describe(self) -> str:
        """Returns the operations as text, for example ``bind_existing=off allocate_new=on``."""
        return f"bind_existing={'on' if self.bind_existing else 'off'} allocate_new={'on' if self.allocate_new else 'off'}"


def read_policy_file(path: Path) -> dict[str, Operations]:
    """Returns the operations of each entity type listed in a policy file.

    Raises ``FileNotFoundError`` for a missing file and ``ValueError`` for a malformed one.
    """
    capabilities = IdentityPolicy(policy_path=path).get_capabilities()
    return {entry.entity_type: Operations(entry.bind_existing, entry.allocate_new) for entry in capabilities}


def parse_capabilities(payload: Mapping[str, Any]) -> dict[str, Operations]:
    """Returns the operations of each entity type in a ``GET /identity/capabilities`` response."""
    return {entry["entity_type"]: Operations(entry["bind_existing"], entry["allocate_new"]) for entry in payload["entities"]}


def read_capabilities(base_url: str) -> dict[str, Operations]:
    """Returns the operations that a running service reports. Raises ``httpx.HTTPError`` when it cannot be read."""
    response = httpx.get(f"{base_url.rstrip('/')}/identity/capabilities", timeout=HTTP_TIMEOUT_SECONDS)
    response.raise_for_status()
    return parse_capabilities(response.json())


def check_policy(policy: Mapping[str, Operations], entity_set: EntitySet, *, cutover_operations: bool = False) -> list[Finding]:
    """Returns the differences between a policy and the entity set.

    Reports a name that is not a target model entity, a tracked type with a SEAD table but
    no entry, and a child or derived type with an operation on. With ``cutover_operations``,
    also reports a tracked type whose operations differ from those decided for the cutover:
    both on, except for ``CREATE_ONLY_TYPES``, which only allocate.
    """
    tracked = [entity.entity_type for entity in entity_set.entities]
    known = {*tracked, *entity_set.without_table, *entity_set.untracked}

    findings = [Finding("unknown_entity_type", name, detail="not a target model entity") for name in sorted(policy.keys() - known)]
    findings += [Finding("missing_policy_entry", name) for name in sorted(set(tracked) - policy.keys())]

    for name in sorted(policy.keys() & set(entity_set.untracked)):
        enabled = policy[name].enabled()
        if enabled:
            findings.append(Finding("untracked_operation_enabled", name, detail=", ".join(enabled)))

    if cutover_operations:
        for name in sorted(policy.keys() & set(tracked)):
            decided = Operations(bind_existing=name not in CREATE_ONLY_TYPES, allocate_new=True)
            if policy[name] != decided:
                detail = f"policy has {policy[name].describe()}, the cutover needs {decided.describe()}"
                findings.append(Finding("operations_differ", name, detail=detail))

    return findings
