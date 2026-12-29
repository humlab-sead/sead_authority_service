"""Caller authentication and operation grants for every HTTP request.

``CallerAuthMiddleware`` runs before the application. It answers 401 when a
request has no known caller token, and 403 when the caller lacks the grant for
the requested operation. Only ``GET /is_alive`` works without a token.

Callers are configured under ``api_access.callers``. The configuration holds
SHA-256 hashes of the tokens, never the tokens themselves. Missing or invalid
configuration refuses callers; it never opens access.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from loguru import logger
from starlette.responses import JSONResponse
from starlette.routing import compile_path
from starlette.types import ASGIApp, Receive, Scope, Send

from src.configuration import ConfigValue

_CALLERS_CONFIG_PATH = "api_access:callers"
_MAX_TOKEN_SLOTS = 2
_SHA256_HEX = re.compile(r"[0-9a-fA-F]{64}")
_PUBLIC_METHOD = "GET"
_PUBLIC_PATH = "/is_alive"
_WEBSOCKET_POLICY_VIOLATION = 1008


class Grant(StrEnum):
    """Operations that a caller can be allowed to use."""

    RECONCILIATION = "reconciliation"
    SIMS_RESOLVE = "sims.resolve"
    SIMS_BINDING_SETS_READ = "sims.binding_sets.read"
    SIMS_BINDING_SETS_CONFIRM = "sims.binding_sets.confirm"
    SIMS_BINDING_SETS_REJECT = "sims.binding_sets.reject"
    SIMS_BINDING_SETS_ASSOCIATE = "sims.binding_sets.associate"
    SIMS_DETECT_CHANGE = "sims.detect_change"
    SIMS_CONTRACTS_REGISTER = "sims.contracts.register"
    SIMS_CONTRACTS_READ = "sims.contracts.read"
    SIMS_CAPABILITIES_READ = "sims.capabilities.read"
    SIMS_SCOPES_READ = "sims.scopes.read"
    SERVICE_INFO = "service_info"


ROUTE_GRANTS: dict[tuple[str, str], Grant] = {
    ("GET", "/reconcile"): Grant.RECONCILIATION,
    ("POST", "/reconcile"): Grant.RECONCILIATION,
    ("POST", "/reconcile/verify-candidates"): Grant.RECONCILIATION,
    ("GET", "/reconcile/readiness"): Grant.RECONCILIATION,
    ("GET", "/reconcile/properties"): Grant.RECONCILIATION,
    ("GET", "/reconcile/preview"): Grant.RECONCILIATION,
    ("GET", "/records/types"): Grant.RECONCILIATION,
    ("GET", "/records/{type}/details"): Grant.RECONCILIATION,
    ("GET", "/records/{type}"): Grant.RECONCILIATION,
    ("GET", "/suggest/entity"): Grant.RECONCILIATION,
    ("GET", "/suggest/type"): Grant.RECONCILIATION,
    ("GET", "/suggest/property"): Grant.RECONCILIATION,
    ("GET", "/flyout/entity"): Grant.RECONCILIATION,
    ("POST", "/flyout/entity"): Grant.RECONCILIATION,
    ("POST", "/identity/resolve"): Grant.SIMS_RESOLVE,
    ("GET", "/identity/binding-sets/{binding_set_uuid}"): Grant.SIMS_BINDING_SETS_READ,
    ("POST", "/identity/binding-sets/{binding_set_uuid}/confirm"): Grant.SIMS_BINDING_SETS_CONFIRM,
    ("POST", "/identity/binding-sets/{binding_set_uuid}/reject"): Grant.SIMS_BINDING_SETS_REJECT,
    ("POST", "/identity/binding-sets/{binding_set_uuid}/change-request"): Grant.SIMS_BINDING_SETS_ASSOCIATE,
    ("POST", "/identity/detect-change"): Grant.SIMS_DETECT_CHANGE,
    ("POST", "/identity/scope-contracts"): Grant.SIMS_CONTRACTS_REGISTER,
    ("GET", "/identity/scope-contracts"): Grant.SIMS_CONTRACTS_READ,
    ("GET", "/identity/capabilities"): Grant.SIMS_CAPABILITIES_READ,
    ("GET", "/identity/scopes"): Grant.SIMS_SCOPES_READ,
    ("GET", "/docs"): Grant.SERVICE_INFO,
    ("GET", "/docs/oauth2-redirect"): Grant.SERVICE_INFO,
    ("GET", "/redoc"): Grant.SERVICE_INFO,
    ("GET", "/openapi.json"): Grant.SERVICE_INFO,
    ("GET", "/whoami"): Grant.SERVICE_INFO,
}
"""Grant needed for each method and path template. A request that is not listed is refused."""

_ROUTE_PATTERNS: tuple[tuple[str, re.Pattern[str], str, Grant], ...] = tuple(
    (method, compile_path(template)[0], template, grant) for (method, template), grant in ROUTE_GRANTS.items()
)


@dataclass(frozen=True)
class ApiCaller:
    """One configured caller. ``token_sha256`` is empty when the caller is disabled."""

    name: str
    grants: frozenset[Grant]
    token_sha256: tuple[str, ...]


@dataclass(frozen=True)
class CallerPolicy:
    """The callers that may use the API. An empty policy refuses everyone."""

    callers: tuple[ApiCaller, ...] = ()

    @classmethod
    def from_config(cls) -> CallerPolicy:
        """Reads the callers from ``api_access.callers``. Returns an empty policy when they cannot be read."""
        try:
            raw_callers: object = ConfigValue(_CALLERS_CONFIG_PATH).resolve()
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("API caller configuration could not be read ({}); every caller is refused", type(exc).__name__)
            return cls()
        if raw_callers is None:
            logger.warning("No API callers are configured; every caller is refused")
            return cls()
        if not isinstance(raw_callers, list):
            logger.warning("API caller configuration is not a list; every caller is refused")
            return cls()
        return cls(callers=_to_callers(raw_callers))

    def authenticate(self, token: bytes) -> ApiCaller | None:
        """Returns the caller that owns *token*, or None. Compares the token's hash with every configured hash."""
        digest: str = hashlib.sha256(token).hexdigest()
        found: ApiCaller | None = None
        for caller in self.callers:
            for expected in caller.token_sha256:
                if hmac.compare_digest(digest, expected):
                    found = caller
        return found


class _InvalidEntry(ValueError):
    """Raised for an unusable caller entry. The message never contains configured values."""


def _caller_name(entry: object) -> str:
    """Returns the trimmed caller name, or an empty string when the entry has none."""
    name: object = entry.get("name") if isinstance(entry, dict) else None
    return name.strip() if isinstance(name, str) else ""


def _to_caller(entry: object) -> ApiCaller:
    """Converts one configured entry. Raises _InvalidEntry when any part of it is unusable."""
    if not isinstance(entry, dict):
        raise _InvalidEntry("it is not a mapping")
    name: str = _caller_name(entry)
    if not name:
        raise _InvalidEntry("it has no name")

    raw_grants: object = entry.get("grants")
    if not isinstance(raw_grants, list):
        raise _InvalidEntry("grants is not a list")
    known_grants: set[str] = {grant.value for grant in Grant}
    if not all(isinstance(grant, str) and grant in known_grants for grant in raw_grants):
        raise _InvalidEntry("it has an unknown grant")

    raw_hashes: object = entry.get("token_sha256")
    if not isinstance(raw_hashes, list):
        raise _InvalidEntry("token_sha256 is not a list")
    if len(raw_hashes) > _MAX_TOKEN_SLOTS:
        raise _InvalidEntry(f"token_sha256 has more than {_MAX_TOKEN_SLOTS} values")
    hashes: list[object] = [value for value in raw_hashes if value is not None and value != ""]
    if not all(isinstance(value, str) and _SHA256_HEX.fullmatch(value) for value in hashes):
        raise _InvalidEntry("token_sha256 has a value that is not 64 hexadecimal characters")

    return ApiCaller(
        name=name,
        grants=frozenset(Grant(grant) for grant in raw_grants),
        token_sha256=tuple(dict.fromkeys(str(value).lower() for value in hashes)),
    )


def _to_callers(raw_callers: Sequence[object]) -> tuple[ApiCaller, ...]:
    """Converts the configured entries. Ignores unusable entries, and all entries that share a name or a hash.

    Logs one warning per ignored entry with its position, its name and the reason.
    """
    parsed: list[tuple[int, ApiCaller]] = []
    for position, entry in enumerate(raw_callers, start=1):
        try:
            parsed.append((position, _to_caller(entry)))
        except _InvalidEntry as exc:
            _warn_ignored(position, _caller_name(entry), str(exc))

    names: Counter[str] = Counter(caller.name for _, caller in parsed)
    hashes: Counter[str] = Counter(value for _, caller in parsed for value in caller.token_sha256)
    callers: list[ApiCaller] = []
    for position, caller in parsed:
        if names[caller.name] > 1:
            _warn_ignored(position, caller.name, "another entry has the same name")
        elif any(hashes[value] > 1 for value in caller.token_sha256):
            _warn_ignored(position, caller.name, "another entry has the same token hash")
        else:
            if not caller.token_sha256:
                logger.info("API caller '{}' has no token hash and is disabled", caller.name)
            callers.append(caller)
    return tuple(callers)


def _warn_ignored(position: int, name: str, reason: str) -> None:
    label: str = f" ('{name}')" if name else ""
    logger.warning("Ignoring API caller entry {}{}: {}", position, label, reason)


def _match_route(method: str, path: str) -> tuple[str, Grant] | None:
    """Returns the path template and grant for a request, or None when it is not listed. HEAD counts as GET."""
    listed_method: str = "GET" if method == "HEAD" else method
    for route_method, pattern, template, grant in _ROUTE_PATTERNS:
        if route_method == listed_method and pattern.match(path):
            return template, grant
    return None


def _bearer_token(scope: Scope) -> tuple[bytes | None, str]:
    """Returns the bearer token, or None with the reason why there is none."""
    values: list[bytes] = [value for name, value in scope["headers"] if name.lower() == b"authorization"]
    if not values:
        return None, "no Authorization header"
    if len(values) > 1:
        return None, "more than one Authorization header"
    scheme, _, token = values[0].partition(b" ")
    if scheme.lower() != b"bearer" or not token or token.split() != [token]:
        return None, "the Authorization header is not a bearer token"
    return token, ""


class CallerAuthMiddleware:
    """Refuses a request before the application sees it unless its caller may use the operation.

    Reads the policy from ``app.state.caller_policy`` and refuses everything
    while it is missing. Does not read the request body.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            # The service has no websocket routes. Closing before accepting refuses the connection.
            await receive()
            await send({"type": "websocket.close", "code": _WEBSOCKET_POLICY_VIOLATION})
            return
        if scope["method"] == _PUBLIC_METHOD and scope["path"] == _PUBLIC_PATH:
            await self.app(scope, receive, send)
            return

        route: tuple[str, Grant] | None = _match_route(scope["method"], scope["path"])
        policy: CallerPolicy | None = getattr(scope["app"].state, "caller_policy", None)
        token, reason = _bearer_token(scope)
        caller: ApiCaller | None = None
        if policy is None:
            reason = "no caller policy is loaded"
        elif token is not None:
            caller = policy.authenticate(token)
            reason = "unknown token"

        if caller is None:
            _log_refusal(401, reason, None, route, scope)
            response = JSONResponse({"detail": "A valid bearer token is required"}, 401, {"WWW-Authenticate": "Bearer"})
            await response(scope, receive, send)
            return
        if route is None or route[1] not in caller.grants:
            _log_refusal(403, "unlisted path" if route is None else f"missing grant {route[1]}", caller, route, scope)
            response = JSONResponse({"detail": "The caller is not allowed to use this operation"}, 403)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _log_refusal(status: int, reason: str, caller: ApiCaller | None, route: tuple[str, Grant] | None, scope: Scope) -> None:
    """Logs a refused request. Leaves out headers, the query string and the raw path."""
    client = scope.get("client")
    logger.warning(
        "Refused API request with {}: {}; caller={}, method={}, path={}, client={}",
        status,
        reason,
        caller.name if caller else "unknown",
        scope["method"],
        route[0] if route else "unlisted path",
        client[0] if client else "unknown",
    )
