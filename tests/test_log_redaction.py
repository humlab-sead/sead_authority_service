"""Checks that logs contain useful warnings but no tokens and no query text."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from loguru import logger

from src.api.caller_auth import ApiCaller, CallerAuthMiddleware, CallerPolicy, Grant
from src.api.identity_router import get_config_dep, get_contract_registration_policy, get_identity_service, identity_router
from src.api.router import get_config_dependency, router
from src.configuration import ConfigFactory, MockConfigProvider, set_config_provider
from src.identity.contracts import ContractCaller, ContractRegistrationPolicy
from src.utility import configure_logging

TOKEN = "recognizable-token-7c1f"
QUERY = "recognizable-query-5d2a"


@pytest.fixture(name="logs")
def _logs() -> Iterator[list[str]]:
    """Collects all log output of one test, including tracebacks."""
    messages: list[str] = []
    handler = logger.add(lambda message: messages.append(str(message)), level="DEBUG", format="{level} {message}", diagnose=False)
    yield messages
    logger.remove(handler)


@pytest.fixture(name="configure")
def _configure() -> Iterator[Callable[[dict], None]]:
    """Installs a configuration for one test and restores the earlier one."""
    previous = set_config_provider(MockConfigProvider(ConfigFactory().load(source={})))
    yield lambda source: set_config_provider(MockConfigProvider(ConfigFactory().load(source=source))) and None
    set_config_provider(previous)


@pytest.fixture(name="client")
def _client() -> TestClient:
    """Client for the API routes behind the caller check, with one caller that has every grant."""
    app = FastAPI()
    app.include_router(router)
    app.include_router(identity_router)
    app.add_middleware(CallerAuthMiddleware)
    policy = MagicMock()
    policy.authenticate.side_effect = lambda token: ApiCaller("tester", frozenset(Grant), ()) if token == b"good" else None
    app.state.caller_policy = policy
    app.dependency_overrides[get_config_dependency] = lambda: {}
    app.dependency_overrides[get_config_dep] = lambda: {}
    app.dependency_overrides[get_identity_service] = lambda: None
    app.dependency_overrides[get_contract_registration_policy] = lambda: ContractRegistrationPolicy(
        (ContractCaller("registrar", "expected", ("provider://a/",)),)
    )
    return TestClient(app)


GOOD = {"Authorization": "Bearer good"}


@pytest.mark.parametrize(
    ("callers", "warning"),
    [
        ([{"token": TOKEN, "scope_prefixes": ["provider://"]}], "entry 1: it has no name"),
        ([{"name": {TOKEN: TOKEN}, "scope_prefixes": ["provider://"]}], "entry 1: it has no name"),
        ([{"name": "shape-shifter", "token": TOKEN}], "entry 1 ('shape-shifter'): it has no valid scope prefixes"),
        ([{"name": "shape-shifter", "token": TOKEN, "scope_prefixes": "provider://"}], "it has no valid scope prefixes"),
        ([TOKEN], "entry 1: it is not a mapping"),
        ([[TOKEN]], "entry 1: it is not a mapping"),
        ({"shape-shifter": {"token": TOKEN}}, "callers are not a list"),
    ],
    ids=["no-name", "name-not-text", "no-prefixes", "string-prefixes", "string-entry", "list-entry", "callers-mapping"],
)
def test_invalid_registration_entry_is_reported_without_its_contents(
    configure: Callable[[dict], None], logs: list[str], callers: object, warning: str
) -> None:
    configure({"identity": {"contract_registration": {"callers": callers}}})

    assert not ContractRegistrationPolicy.from_config().callers

    text = "".join(logs)
    assert warning in text
    assert TOKEN not in text


def test_unreadable_configuration_is_reported_by_error_type(logs: list[str]) -> None:
    with (
        patch("src.identity.contracts.ConfigValue.resolve", side_effect=RuntimeError(TOKEN)),
        patch("src.api.caller_auth.ConfigValue.resolve", side_effect=RuntimeError(TOKEN)),
    ):
        assert not ContractRegistrationPolicy.from_config().callers
        assert not CallerPolicy.from_config().callers

    text = "".join(logs)
    assert text.count("RuntimeError") == 2
    assert TOKEN not in text


def test_invalid_api_caller_entry_is_reported_without_its_contents(configure: Callable[[dict], None], logs: list[str]) -> None:
    configure({"api_access": {"callers": [{"name": "caller", "grants": ["reconciliation"], "token_sha256": [TOKEN]}]}})

    assert not CallerPolicy.from_config().callers

    text = "".join(logs)
    assert "entry 1 ('caller')" in text
    assert "64 hexadecimal characters" in text
    assert TOKEN not in text


def test_refused_bearer_token_is_logged_without_request_data(client: TestClient, logs: list[str]) -> None:
    client.get(f"/suggest/entity?prefix={QUERY}", headers={"Authorization": f"Bearer {TOKEN}"})
    client.get(f"/{QUERY}?token={TOKEN}", headers=GOOD)

    text = "".join(logs)
    assert "401: unknown token; caller=unknown, method=GET, path=/suggest/entity, client=testclient" in text
    assert "403: unlisted path; caller=tester, method=GET, path=unlisted path" in text
    assert TOKEN not in text
    assert QUERY not in text


@pytest.mark.parametrize(
    ("caller", "token", "scope", "expected"),
    [
        ("registrar", TOKEN, "provider://a/b", "invalid registration token; caller=registrar"),
        (TOKEN, TOKEN, "provider://a/b", "unknown or missing caller name; caller=unknown"),
        ("registrar", "expected", f"provider://{QUERY}", "scope is outside the permitted prefixes; caller=registrar"),
    ],
)
def test_refused_registration_is_logged_without_request_data(
    client: TestClient, logs: list[str], caller: str, token: str, scope: str, expected: str
) -> None:
    response = client.post(
        "/identity/scope-contracts",
        json={"scope_name": scope, "entities": [{"entity_type": "site", "business_keys": ["name"]}]},
        headers={"X-SIMS-Caller": caller, "X-SIMS-Caller-Token": token, **GOOD},
    )

    assert response.status_code == 403
    text = "".join(logs)
    assert f"Refused contract registration: {expected}" in text
    for value in (TOKEN, QUERY, "expected"):
        assert value not in text


def test_reconciliation_logs_no_query_text(configure: Callable[[dict], None], client: TestClient, logs: list[str]) -> None:
    configure({"options": {"default_query_limit": 5}})
    strategy = MagicMock()
    strategy.find_candidates = AsyncMock(return_value=[])
    strategy.as_candidates.return_value = []
    query = {"query": QUERY, "type": "site", "limit": 3}

    with patch("src.reconcile.Strategies") as strategies:
        strategies.items = {"site": lambda: strategy}
        assert client.post("/reconcile", json={"queries": {"q0": query}}, headers=GOOD).status_code == 200
    invalid = client.post("/reconcile", json={"queries": {"q1": {"query": [QUERY]}}}, headers=GOOD)
    client.post("/reconcile", data={QUERY: "x"}, headers=GOOD)

    assert invalid.status_code == 400
    text = "".join(logs)
    assert "Processing query q0: type=site, limit=3" in text
    assert "Invalid query q1: ValidationError" in text
    assert QUERY not in text


def test_invalid_flyout_request_logs_the_error_type_only(client: TestClient, logs: list[str]) -> None:
    with patch("src.suggest.render_flyout_preview", AsyncMock(side_effect=ValueError(QUERY))):
        assert client.get("/flyout/entity", params={"id": QUERY}, headers=GOOD).status_code == 400

    text = "".join(logs)
    assert "Invalid flyout request: ValueError" in text
    assert QUERY not in text


@pytest.mark.parametrize(
    "handlers", [[{"sink": "sead_authority.log", "level": "DEBUG", "diagnose": True}], []], ids=["configured", "default"]
)
def test_traceback_omits_variable_values_even_with_diagnose_on(tmp_path: Path, handlers: list[dict]) -> None:
    def fail(token: str) -> None:
        raise RuntimeError(f"failed with a token of {len(token)} characters")

    try:
        configure_logging({"folder": str(tmp_path), "handlers": handlers})
        try:
            fail(TOKEN)
        except RuntimeError:
            logger.exception("Operation failed")
    finally:
        logger.remove()

    text = (tmp_path / "sead_authority.log").read_text(encoding="utf-8")
    assert "Operation failed" in text
    assert "RuntimeError: failed with a token of" in text
    assert TOKEN not in text
