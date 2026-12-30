"""Tests for caller authentication and operation grants.

Requests run against the application from ``main.py`` with mocked services, or
against a stub application that answers every request that gets through. No
database or local ``.env`` is used.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml
from fastapi.testclient import TestClient
from loguru import logger
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.websockets import WebSocketDisconnect

from main import app
from src.api.caller_auth import ROUTE_GRANTS, ApiCaller, CallerAuthMiddleware, CallerPolicy, Grant
from src.api.identity_router import (
    get_config_dep,
    get_contract_registration_policy,
    get_identity_policy,
    get_identity_service,
)
from src.api.router import get_config_dependency
from src.configuration import ConfigFactory, MockConfigProvider, reset_config_provider, set_config_provider
from src.identity.contracts import ContractCaller, ContractRegistrationPolicy
from tests.identity.test_api import _make_policy_mock, _make_service_mock

TOKEN = "current-token-value"
NEXT_TOKEN = "next-token-value"
UUID_TEXT = "6f1f3c0e-3f0b-4c39-9f43-0d4b2a5f7c11"
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
ALL_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
SIMS_GRANTS = {grant for grant in Grant if grant.startswith("sims.")}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def bearer(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def policy_with(*grants: Grant, tokens: tuple[str, ...] = (TOKEN,)) -> CallerPolicy:
    return CallerPolicy((ApiCaller("test-caller", frozenset(grants), tuple(token_hash(token) for token in tokens)),))


def concrete_path(template: str) -> str:
    return template.replace("{binding_set_uuid}", UUID_TEXT).replace("{type}", "site")


@pytest.fixture(name="load_policy")
def _load_policy() -> Iterator[Callable[[object], CallerPolicy]]:
    """Returns a function that loads the policy from the given ``api_access.callers`` value."""
    previous = set_config_provider(MockConfigProvider(ConfigFactory().load(source={})))

    def load(callers: object) -> CallerPolicy:
        set_config_provider(MockConfigProvider(ConfigFactory().load(source={"api_access": {"callers": callers}})))
        return CallerPolicy.from_config()

    yield load
    set_config_provider(previous)


@pytest.fixture(name="warnings")
def _warnings() -> Iterator[list[str]]:
    """Collects the text of warnings logged during one test."""
    messages: list[str] = []
    handler = logger.add(lambda message: messages.append(str(message)), level="WARNING", format="{message}")
    yield messages
    logger.remove(handler)


@pytest.fixture(name="service")
def _service(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Injects a mocked identity service and configuration into the real application."""
    service = _make_service_mock(
        register_scope_contracts=AsyncMock(
            return_value={"scope_name": "provider://a/b", "scope_uuid": UUID_TEXT, "entities": []},
        ),
        list_scope_contracts=AsyncMock(return_value=[]),
    )
    registration = ContractRegistrationPolicy((ContractCaller("registrar", "registration-token", ("provider://a/",)),))
    overrides: dict[Callable[..., Any], Callable[..., Any]] = {
        get_identity_service: lambda: service,
        get_config_dep: MagicMock,
        get_config_dependency: MagicMock,
        get_identity_policy: _make_policy_mock,
        get_contract_registration_policy: lambda: registration,
    }
    for dependency, override in overrides.items():
        # FastAPI reads the parameters of an override, so wrap it in a function without any.
        monkeypatch.setitem(app.dependency_overrides, dependency, lambda override=override: override())
    return service


@pytest.fixture(name="client")
def _client(service: MagicMock, monkeypatch: pytest.MonkeyPatch) -> TestClient:  # pylint: disable=unused-argument
    """Client for the real application, without a loaded policy."""
    monkeypatch.setattr(app.state, "caller_policy", None, raising=False)
    return TestClient(app)


def stub_client(policy: CallerPolicy | None) -> TestClient:
    """Client for an application that answers 200 to every request that the middleware lets through."""

    async def reached(_: Request) -> PlainTextResponse:
        return PlainTextResponse("reached")

    stub = Starlette(routes=[Route("/{path:path}", reached, methods=ALL_METHODS)])
    stub.add_middleware(CallerAuthMiddleware)
    if policy is not None:
        stub.state.caller_policy = policy
    return TestClient(stub)


# ---------------------------------------------------------------------------
# Route table
# ---------------------------------------------------------------------------


def test_every_operation_and_documentation_route_has_a_grant() -> None:
    operations = {(method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item}
    documentation = {("GET", route.path) for route in app.routes if isinstance(route, Route) and not route.include_in_schema}

    assert {path for _, path in documentation} == {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
    assert set(ROUTE_GRANTS) == (operations | documentation) - {("GET", "/is_alive")}


# ---------------------------------------------------------------------------
# Refused requests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("headers", "query"),
    [
        ([], ""),
        ([("Authorization", "Bearer wrong")], ""),
        ([("Authorization", f"Bearer {TOKEN}"), ("Authorization", f"Bearer {TOKEN}")], ""),
        ([("Authorization", f"Basic {TOKEN}")], ""),
        ([("Authorization", TOKEN)], ""),
        ([("Authorization", "Bearer")], ""),
        ([], f"?access_token={TOKEN}&token={TOKEN}"),
    ],
    ids=["no-token", "wrong-token", "two-headers", "other-scheme", "no-scheme", "empty-token", "token-in-url"],
)
def test_every_route_needs_one_valid_bearer_token(
    client: TestClient, service: MagicMock, headers: list[tuple[str, str]], query: str
) -> None:
    app.state.caller_policy = policy_with(*Grant)

    for method, template in ROUTE_GRANTS:
        response = client.request(method, concrete_path(template) + query, headers=headers)

        assert response.status_code == 401, (method, template)
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json() == {"detail": "A valid bearer token is required"}
    assert not service.method_calls


def test_malformed_body_without_a_token_is_not_parsed(client: TestClient) -> None:
    app.state.caller_policy = policy_with(*Grant)

    assert client.post("/identity/resolve", content=b"{not json").status_code == 401
    assert client.post("/identity/resolve", content=b"{not json", headers=bearer()).status_code == 422


@pytest.mark.parametrize("policy", [None, CallerPolicy(), policy_with(*Grant, tokens=())], ids=["missing", "empty", "no-hashes"])
def test_without_a_usable_caller_only_the_health_check_works(client: TestClient, policy: CallerPolicy | None) -> None:
    app.state.caller_policy = policy

    assert client.get("/is_alive").json() == {"status": "alive"}
    for token in (TOKEN, ""):
        assert client.get("/identity/capabilities", headers=bearer(token)).status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/nothing"),
        ("GET", "/is_alive/"),
        ("GET", "//is_alive"),
        ("POST", "/is_alive"),
        ("GET", "/reconcile/"),
        ("DELETE", "/reconcile"),
    ],
)
def test_unlisted_path_or_method_is_refused(method: str, path: str) -> None:
    client = stub_client(policy_with(*Grant))
    url = f"http://testserver{path}"

    assert client.request(method, url).status_code == 401
    assert client.request(method, url, headers=bearer()).status_code == 403


def test_browser_preflight_is_refused(client: TestClient) -> None:
    app.state.caller_policy = policy_with(*Grant)

    response = client.options("/reconcile", headers={"Origin": "http://localhost:3333", "Access-Control-Request-Method": "POST"})

    assert response.status_code == 401


def test_websocket_connection_is_closed() -> None:
    with pytest.raises(WebSocketDisconnect):
        with stub_client(policy_with(*Grant)).websocket_connect("/reconcile", headers=bearer()):
            pass


# ---------------------------------------------------------------------------
# Grants
# ---------------------------------------------------------------------------

SIMS_REQUESTS: dict[tuple[str, str], tuple[dict[str, Any], str | None]] = {
    ("POST", "/identity/resolve"): (
        {
            "json": {
                "scope_name": "sead://admin",
                "run_id": "run",
                "submission_name": "batch",
                "requests": [{"entity_type": "site", "primary_signal": {"identity_type": "business_key", "identity_value": "A"}}],
            }
        },
        "resolve_batch",
    ),
    ("GET", "/identity/binding-sets/{binding_set_uuid}"): ({}, "get_binding_set"),
    ("POST", "/identity/binding-sets/{binding_set_uuid}/confirm"): ({}, "confirm_binding_set"),
    ("POST", "/identity/binding-sets/{binding_set_uuid}/reject"): ({}, "reject_binding_set"),
    ("POST", "/identity/binding-sets/{binding_set_uuid}/change-request"): (
        {"json": {"change_request_name": "CR"}},
        "associate_change_request",
    ),
    ("POST", "/identity/detect-change"): ({"json": {"tracked_identity_uuid": UUID_TEXT, "content_hash": "abc"}}, "detect_change"),
    ("POST", "/identity/scope-contracts"): (
        {
            "json": {"scope_name": "provider://a/b", "entities": [{"entity_type": "site", "business_keys": ["name"]}]},
            "headers": {"X-SIMS-Caller": "registrar", "X-SIMS-Caller-Token": "registration-token"},
        },
        "register_scope_contracts",
    ),
    ("GET", "/identity/scope-contracts"): ({"params": {"scope_name": "provider://a/b"}}, "list_scope_contracts"),
    ("GET", "/identity/capabilities"): ({}, None),
    ("GET", "/identity/scopes"): ({}, "list_scopes"),
}


def test_all_sims_operations_are_covered() -> None:
    assert set(SIMS_REQUESTS) == {route for route, grant in ROUTE_GRANTS.items() if grant in SIMS_GRANTS}


@pytest.mark.parametrize("operation", SIMS_REQUESTS, ids=" ".join)
def test_sims_operation_needs_its_own_grant(client: TestClient, service: MagicMock, operation: tuple[str, str]) -> None:
    method, template = operation
    arguments, service_method = SIMS_REQUESTS[operation]
    request = {**arguments, "headers": {**arguments.get("headers", {}), **bearer()}}
    grant = ROUTE_GRANTS[operation]

    app.state.caller_policy = policy_with(*(set(Grant) - {grant}))
    refused = client.request(method, concrete_path(template), **request)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "The caller is not allowed to use this operation"}
    assert not service.method_calls

    app.state.caller_policy = policy_with(grant)
    assert client.request(method, concrete_path(template), **request).status_code == 200
    if service_method is not None:
        getattr(service, service_method).assert_awaited_once()


def test_head_needs_the_grant_of_get() -> None:
    assert stub_client(policy_with(Grant.RECONCILIATION)).head("/reconcile", headers=bearer()).status_code == 200
    assert stub_client(policy_with(Grant.SIMS_RESOLVE)).head("/reconcile", headers=bearer()).status_code == 403


def test_documentation_opens_only_with_the_service_info_grant(client: TestClient) -> None:
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
        app.state.caller_policy = policy_with(Grant.SERVICE_INFO)
        assert client.get(path, headers=bearer()).status_code == 200
        app.state.caller_policy = policy_with(*(set(Grant) - {Grant.SERVICE_INFO}))
        assert client.get(path, headers=bearer()).status_code == 403


@pytest.mark.parametrize(
    ("grants", "headers"),
    [
        ([Grant.SIMS_CONTRACTS_REGISTER], {"X-SIMS-Caller": "registrar", "X-SIMS-Caller-Token": "wrong"}),
        ([Grant.SIMS_CONTRACTS_REGISTER], {}),
        ([Grant.SIMS_CONTRACTS_READ], {"X-SIMS-Caller": "registrar", "X-SIMS-Caller-Token": "registration-token"}),
    ],
    ids=["wrong-registration-token", "no-registration-token", "no-grant"],
)
def test_contract_registration_needs_grant_and_registration_token(
    client: TestClient, service: MagicMock, grants: list[Grant], headers: dict[str, str]
) -> None:
    app.state.caller_policy = policy_with(*grants)
    arguments, _ = SIMS_REQUESTS[("POST", "/identity/scope-contracts")]

    response = client.post("/identity/scope-contracts", json=arguments["json"], headers={**headers, **bearer()})

    assert response.status_code == 403
    service.register_scope_contracts.assert_not_called()


def test_contract_registration_keeps_the_prefix_check(client: TestClient, service: MagicMock) -> None:
    app.state.caller_policy = policy_with(*Grant)
    arguments, _ = SIMS_REQUESTS[("POST", "/identity/scope-contracts")]
    body = {**arguments["json"], "scope_name": "provider://other/b"}

    response = client.post("/identity/scope-contracts", json=body, headers={**arguments["headers"], **bearer()})

    assert response.status_code == 403
    service.register_scope_contracts.assert_not_called()


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def entry(**changes: object) -> dict[str, object]:
    return {"name": "caller", "grants": ["reconciliation"], "token_sha256": [token_hash(TOKEN), ""], **changes}


def allowed_routes(client: TestClient) -> set[tuple[str, str]]:
    return {route for route in ROUTE_GRANTS if client.request(route[0], concrete_path(route[1]), headers=bearer()).status_code == 200}


def test_reconciliation_only_caller_needs_configuration_only(load_policy: Callable[[object], CallerPolicy]) -> None:
    client = stub_client(load_policy([entry(name="new-reconciliation-client")]))

    assert allowed_routes(client) == {route for route, grant in ROUTE_GRANTS.items() if grant is Grant.RECONCILIATION}


def test_current_and_next_token_work_during_rotation(load_policy: Callable[[object], CallerPolicy]) -> None:
    def statuses(slots: list[str]) -> list[int]:
        client = stub_client(load_policy([entry(token_sha256=slots)]))
        return [client.get("/reconcile", headers=bearer(token)).status_code for token in (TOKEN, NEXT_TOKEN)]

    assert statuses([token_hash(TOKEN), token_hash(NEXT_TOKEN)]) == [200, 200]
    assert statuses([token_hash(NEXT_TOKEN), ""]) == [401, 200]
    assert statuses(["", ""]) == [401, 401]


@pytest.mark.parametrize(
    "callers",
    [
        ["recognizable-secret"],
        [entry(name="")],
        [{"grants": ["reconciliation"], "token_sha256": [token_hash(TOKEN)]}],
        [entry(name={"recognizable-secret": 1})],
        [entry(grants=["reconciliation", "recognizable-secret"])],
        [entry(grants="reconciliation")],
        [entry(grants=[["reconciliation"]])],
        [entry(token_sha256=token_hash(TOKEN))],
        [entry(token_sha256=[token_hash(TOKEN), "recognizable-secret"])],
        [entry(token_sha256=[token_hash(TOKEN), "", ""])],
        [entry(), entry(token_sha256=[token_hash(NEXT_TOKEN)])],
        [entry(), entry(name="other")],
        {"caller": entry()},
        "recognizable-secret",
    ],
    ids=[
        "not-a-mapping",
        "empty-name",
        "no-name",
        "name-not-text",
        "unknown-grant",
        "grants-not-a-list",
        "grant-not-text",
        "hashes-not-a-list",
        "bad-hash",
        "too-many-hashes",
        "same-name",
        "same-hash",
        "callers-mapping",
        "callers-text",
    ],
)
def test_invalid_configuration_refuses_the_caller_and_warns_without_values(
    load_policy: Callable[[object], CallerPolicy], warnings: list[str], callers: object
) -> None:
    policy = load_policy(callers)

    assert policy.callers == ()
    assert stub_client(policy).get("/reconcile", headers=bearer()).status_code == 401
    configuration_warnings = [text for text in warnings if "Refused API request" not in text]
    assert len(configuration_warnings) == (len(callers) if isinstance(callers, list) else 1)
    text = "".join(warnings)
    for value in ("recognizable-secret", TOKEN, token_hash(TOKEN), token_hash(NEXT_TOKEN)):
        assert value not in text


def test_invalid_entry_does_not_disable_other_callers(load_policy: Callable[[object], CallerPolicy], warnings: list[str]) -> None:
    policy = load_policy([entry(name="broken", grants=["typo"]), entry()])

    assert [caller.name for caller in policy.callers] == ["caller"]
    assert len(warnings) == 1
    assert "entry 1 ('broken')" in warnings[0]


def test_unreadable_configuration_gives_an_empty_policy() -> None:
    previous = set_config_provider(MockConfigProvider(ConfigFactory().load(source={})))
    try:
        assert CallerPolicy.from_config() == CallerPolicy()
        reset_config_provider()
        assert CallerPolicy.from_config() == CallerPolicy()
    finally:
        set_config_provider(previous)


class TestRepositoryConfiguration:
    """Checks the callers in config/config.yml."""

    OPERATOR_GRANTS = {"sims.binding_sets.read", "sims.capabilities.read", "sims.scopes.read"}
    ALLOCATE_GRANTS = {"sims.resolve", "sims.binding_sets.confirm"}

    @staticmethod
    def callers() -> list[dict[str, Any]]:
        return yaml.safe_load((REPOSITORY_ROOT / "config" / "config.yml").read_text(encoding="utf-8"))["api_access"]["callers"]

    def test_grants_follow_the_approved_matrix(self) -> None:
        shape_shifter = {"reconciliation"} | {
            str(grant) for grant in SIMS_GRANTS - {Grant.SIMS_DETECT_CHANGE, Grant.SIMS_CONTRACTS_READ, Grant.SIMS_SCOPES_READ}
        }

        assert {caller["name"]: set(caller["grants"]) for caller in self.callers()} == {
            "shape-shifter": shape_shifter,
            "sims-operator-1": self.OPERATOR_GRANTS,
            "sims-operator-2": self.OPERATOR_GRANTS,
            "sims-allocate-1": self.ALLOCATE_GRANTS,
        }

    def test_operator_can_use_its_three_reads_only(self) -> None:
        client = stub_client(policy_with(*(Grant(grant) for grant in self.OPERATOR_GRANTS)))

        assert allowed_routes(client) == {
            ("GET", "/identity/binding-sets/{binding_set_uuid}"),
            ("GET", "/identity/capabilities"),
            ("GET", "/identity/scopes"),
        }

    def test_allocation_tool_can_resolve_and_confirm_only(self) -> None:
        client = stub_client(policy_with(*(Grant(grant) for grant in self.ALLOCATE_GRANTS)))

        assert allowed_routes(client) == {
            ("POST", "/identity/resolve"),
            ("POST", "/identity/binding-sets/{binding_set_uuid}/confirm"),
        }

    def test_example_variables_are_listed_and_leave_every_caller_disabled(self, load_policy: Callable[[object], CallerPolicy]) -> None:
        lines = (REPOSITORY_ROOT / "deployment" / "container" / ".env.example").read_text(encoding="utf-8").splitlines()
        example = dict(line.split("=", 1) for line in lines if line.startswith("API_TOKEN_"))
        callers = self.callers()
        variables = [value.removeprefix("${").removesuffix("}") for caller in callers for value in caller["token_sha256"]]

        assert example == dict.fromkeys(variables, "")
        for caller in callers:
            caller["token_sha256"] = [example[value[2:-1]] for value in caller["token_sha256"]]
        policy = load_policy(callers)
        assert len(policy.callers) == 4
        assert all(caller.token_sha256 == () for caller in policy.callers)
        assert policy.authenticate(b"") is None
