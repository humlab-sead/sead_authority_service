"""Capability-contract tests for SIMS identity operations.

Ties the versioned capability contract together: the policy capability
snapshots and the ``GET /identity/capabilities`` response, using the real
``config/identity_policy.yml``.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from main import app, lifespan
from src.api.identity_router import get_config_dep, get_identity_policy, get_identity_service
from src.identity.policy import CAPABILITY_VERSION, IdentityPolicy
from tests.conftest import API_HEADERS

pytestmark = pytest.mark.usefixtures("api_caller")


@pytest.mark.asyncio
async def test_lifespan_runs_startup_and_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    provider = MagicMock()
    provider.is_configured.return_value = True

    async def setup_config() -> None:
        events.append("setup")

    async def shutdown_pool() -> None:
        events.append("shutdown")

    monkeypatch.setattr("main.setup_config_store", setup_config)
    monkeypatch.setattr("main.get_config_provider", lambda: provider)
    monkeypatch.setattr("main.initialize_classifiers", lambda: events.append("classifiers"))
    monkeypatch.setattr("main.validate_record_selection_configuration", lambda: events.append("record_selection"))
    monkeypatch.setattr("main.shutdown_connection_pool", shutdown_pool)

    async with lifespan(app):
        events.append("serving")

    assert events == ["setup", "classifiers", "record_selection", "serving", "shutdown"]


def _make_client() -> TestClient:
    app.dependency_overrides[get_identity_service] = lambda: MagicMock()  # pylint: disable=unnecessary-lambda
    app.dependency_overrides[get_config_dep] = lambda: MagicMock()  # pylint: disable=unnecessary-lambda
    # Pass a zero-arg factory, not the class: FastAPI would otherwise analyze
    # IdentityPolicy.__init__ and treat policy_path as a required query param.
    app.dependency_overrides[get_identity_policy] = lambda: IdentityPolicy()  # pylint: disable=unnecessary-lambda
    return TestClient(app, headers=API_HEADERS)


def test_real_policy_exposes_expected_capabilities() -> None:
    policy = IdentityPolicy()
    caps = {c.entity_type: c for c in policy.get_capabilities()}

    assert caps["site"].bind_existing is True
    assert caps["site"].allocate_new is True

    assert caps["sample"].bind_existing is False
    assert caps["sample"].allocate_new is True

    for entity_type in ("taxa", "taxa_tree_order", "taxa_tree_family", "taxa_tree_genus", "taxa_tree_author"):
        assert caps[entity_type].bind_existing is True
        assert caps[entity_type].allocate_new is True
        assert caps[entity_type].auto_confirm is False

    assert caps["sample_dimension"].bind_existing is False
    assert caps["sample_dimension"].allocate_new is False


def test_capability_endpoint_returns_versioned_list() -> None:
    client = _make_client()
    response = client.get("/identity/capabilities")

    assert response.status_code == 200
    data = response.json()
    assert data["version"] == CAPABILITY_VERSION
    assert data["version"] == "1.1"
    assert data["shared_identity_requests"] is True

    by_type = {e["entity_type"]: e for e in data["entities"]}
    assert by_type["site"] == {
        "entity_type": "site",
        "entity_subtype": "shared_metadata",
        "bind_existing": True,
        "allocate_new": True,
        "auto_confirm": False,
        "accept_uuid": False,
    }


def test_unconfigured_entity_is_absent_from_capabilities() -> None:
    policy = IdentityPolicy()
    caps = {c.entity_type for c in policy.get_capabilities()}

    assert "not_a_real_entity" not in caps
    assert policy.supports("not_a_real_entity", "bind_existing") is False
    assert policy.supports("not_a_real_entity", "allocate_new") is False


def _resolve_one(entity_type: str, approved_id: int | None) -> Response:
    """Sends one resolve request for `entity_type` to the endpoint, with the repository policy."""
    return _make_client().post(
        "/identity/resolve",
        json={
            "scope_name": "sead://reconciliation",
            "run_id": "run-1",
            "submission_name": "batch",
            "requests": [
                {
                    "entity_type": entity_type,
                    "primary_signal": {"identity_type": "business_key", "identity_value": "A"},
                    "approved_aggregate_id": approved_id,
                }
            ],
        },
    )


@pytest.mark.parametrize("entity_type", ["abundance", "sample_dimension"])
@pytest.mark.parametrize(("approved_id", "operation"), [(1, "bind_existing"), (None, "allocate_new")])
def test_resolve_refuses_a_listed_type_with_operations_off(entity_type: str, approved_id: int | None, operation: str) -> None:
    response = _resolve_one(entity_type, approved_id)

    assert response.status_code == 422
    assert response.json()["detail"] == f"Operation '{operation}' is not supported for entity type '{entity_type}'"


def test_resolve_refuses_to_bind_an_existing_sample() -> None:
    response = _resolve_one("sample", 1)

    assert response.status_code == 422
    assert response.json()["detail"] == "Operation 'bind_existing' is not supported for entity type 'sample'"
