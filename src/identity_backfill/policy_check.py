"""Compares an identity policy with the identity entity set.

The policy is read from a policy file or from a running service. Neither needs a database.
"""

import os
import stat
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


def read_token(path: Path) -> str:
    """Returns the caller token from a file that holds one line and that other users cannot read.

    Raises ``OSError`` when the file cannot be read and ``ValueError`` when it cannot be used.
    The messages never contain the token.
    """
    path = path.expanduser()
    with path.open("rb") as file:
        if os.fstat(file.fileno()).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise ValueError(f"Token file {path} is open to other users; run: chmod 600 {path}")
        lines = file.read().splitlines()
    if len(lines) != 1:
        raise ValueError(f"Token file {path} must have exactly one line")
    token = lines[0].strip()
    if not token or not all(0x21 <= byte <= 0x7E for byte in token):
        raise ValueError(f"Token file {path} does not contain a valid token")
    return token.decode("ascii")


def read_capabilities(base_url: str, token: str | None = None) -> dict[str, Operations]:
    """Returns the operations that a running service reports.

    Sends ``token`` as ``Authorization: Bearer`` when it is given. Raises ``PermissionError`` when the
    service refuses the caller, and ``httpx.HTTPError`` when it cannot be read.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    # Redirects and environment proxies stay off, so the token is sent only to the given service.
    response = httpx.get(
        f"{base_url.rstrip('/')}/identity/capabilities",
        headers=headers,
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=False,
        trust_env=False,
    )
    if response.status_code == httpx.codes.UNAUTHORIZED:
        reason = "it does not know the token" if token else "it needs a caller token; use --token-file"
        raise PermissionError(f"HTTP 401 from {base_url}: {reason}")
    if response.status_code == httpx.codes.FORBIDDEN:
        raise PermissionError(f"HTTP 403 from {base_url}: the caller needs the sims.capabilities.read grant")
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
