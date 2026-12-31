"""Tests for configuration setup helpers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml

import main
from src.configuration import setup
from src.configuration.config import Config
from src.configuration.provider import ConfigProvider, ConfigStore, MockConfigProvider, reset_config_provider, set_config_provider
from src.record_selection import RecordSelectionConfigurationError, validate_record_selection_configuration
from src.strategies.configured_classifier import ClassifierConfigurationError, validate_classifier_configuration

# pylint: disable=redefined-outer-name

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def reset_store_and_provider():
    """Reset global store/provider for isolation."""
    ConfigStore.reset_instance()
    reset_config_provider()
    yield
    ConfigStore.reset_instance()
    reset_config_provider()


@pytest.fixture()
def provider_with_config():
    """Use a mock provider for setup tests and restore afterwards."""
    cfg = Config(data={})
    previous: ConfigProvider = set_config_provider(MockConfigProvider(cfg))
    yield cfg
    set_config_provider(previous)


@pytest.mark.asyncio
async def test_setup_connection_pool_sets_runtime_entries(monkeypatch, provider_with_config: Config) -> None:
    """_setup_connection_pool should configure runtime dsn and connection pool."""
    cfg: Config = provider_with_config
    cfg.update(
        {
            "options:database": {
                "user": "u",
                "password": "p",
                "pool_min_size": 2,
                "pool_max_size": 10,
                "pool_timeout": 30.0,
            }
        }
    )

    monkeypatch.setattr(setup, "create_db_uri", lambda **kwargs: "postgresql://test_uri")

    # Mock AsyncConnectionPool
    mock_pool = AsyncMock()
    monkeypatch.setattr(setup, "AsyncConnectionPool", lambda *args, **kwargs: mock_pool)

    await setup._setup_connection_pool(cfg, db_opts_path="options:database")  # pylint: disable=protected-access

    assert cfg.get("runtime:dsn") == "postgresql://test_uri"
    pool = cfg.get("runtime:connection_pool")
    assert pool == mock_pool


@pytest.mark.asyncio
async def test_get_connection_from_pool(provider_with_config: Config) -> None:
    """get_connection should yield connection from pool with auto-commit/rollback."""

    cfg = provider_with_config

    # Create a mock connection with commit/rollback methods
    mock_conn = AsyncMock()
    mock_conn.commit = AsyncMock()
    mock_conn.rollback = AsyncMock()

    # Create a properly mocked pool using the same pattern as conftest.py
    mock_pool = MagicMock()

    def create_connection_cm():
        @asynccontextmanager
        async def connection_context_manager():
            yield mock_conn

        return connection_context_manager()

    mock_pool.connection = MagicMock(side_effect=create_connection_cm)

    cfg.update({"runtime:connection_pool": mock_pool})

    # Use get_connection as a context manager
    async with setup.get_connection() as connection:
        assert connection == mock_conn

    # Verify commit was called (no exception)
    mock_conn.commit.assert_called_once()
    mock_conn.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_get_connection_missing_pool_raises(provider_with_config: Config) -> None:  # pylint: disable=unused-argument
    """get_connection should raise when connection pool is not initialized."""
    # Don't set runtime:connection_pool - this should cause an error

    with pytest.raises(ValueError, match="Connection pool not initialized"):
        async with setup.get_connection():
            pass


def _mock_pool() -> tuple[MagicMock, AsyncMock]:
    """Builds a pool whose connection() always yields the same mock connection."""
    connection = AsyncMock()
    pool = MagicMock()

    @asynccontextmanager
    async def connection_context():
        yield connection

    pool.connection = MagicMock(side_effect=connection_context)
    pool.close = AsyncMock()
    return pool, connection


@pytest.mark.asyncio
async def test_each_connection_function_uses_its_own_pool_and_reuses_only_its_own_connection(provider_with_config: Config) -> None:
    sead_pool, sead_connection = _mock_pool()
    identity_pool, identity_connection = _mock_pool()
    provider_with_config.update({"runtime:connection_pool": sead_pool, "runtime:identity_connection_pool": identity_pool})

    async with setup.get_connection() as outer:
        async with setup.get_identity_connection() as inner:
            async with setup.get_identity_connection() as nested_identity, setup.get_connection() as nested_sead:
                assert (outer, nested_sead) == (sead_connection, sead_connection)
                assert (inner, nested_identity) == (identity_connection, identity_connection)

    async with setup.get_identity_connection() as outer:
        async with setup.get_connection() as inner:
            assert (outer, inner) == (identity_connection, sead_connection)

    assert sead_pool.connection.call_count == 2
    assert identity_pool.connection.call_count == 2


@pytest.mark.asyncio
async def test_error_in_identity_transaction_rolls_back_only_the_identity_connection(provider_with_config: Config) -> None:
    sead_pool, sead_connection = _mock_pool()
    identity_pool, identity_connection = _mock_pool()
    provider_with_config.update({"runtime:connection_pool": sead_pool, "runtime:identity_connection_pool": identity_pool})

    with pytest.raises(RuntimeError, match="boom"):
        async with setup.get_identity_connection():
            async with setup.get_connection():
                pass
            raise RuntimeError("boom")

    identity_connection.rollback.assert_awaited_once()
    identity_connection.commit.assert_not_awaited()
    sead_connection.commit.assert_awaited_once()
    sead_connection.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_identity_connection_never_uses_the_sead_pool(provider_with_config: Config) -> None:
    sead_pool, _ = _mock_pool()
    provider_with_config.update({"runtime:connection_pool": sead_pool})

    with pytest.raises(ValueError, match="Identity connection pool not initialized"):
        async with setup.get_identity_connection():
            pass

    sead_pool.connection.assert_not_called()


SEAD_OPTIONS: dict[str, Any] = {"host": "sead-host", "port": 5432, "dbname": "sead", "user": "reader", "password": "sead-secret"}
IDENTITY_OPTIONS: dict[str, Any] = {"host": "id-host", "port": 5433, "dbname": "identities", "user": "writer", "password": "id-secret"}


async def _setup_from_file(tmp_path: Path, options: dict[str, Any]) -> None:
    """Runs setup_config_store on a configuration file holding the given options."""
    config_file = tmp_path / "config.yml"
    config_file.write_text(yaml.safe_dump({"options": options, "logging": {"folder": str(tmp_path / "logs")}}), encoding="utf-8")
    await setup.setup_config_store(str(config_file), force=True, env_filename="", env_prefix="SEAD_TEST_UNUSED")


@pytest.fixture()
def constructed_pools(monkeypatch: pytest.MonkeyPatch, reset_store_and_provider) -> list[AsyncMock]:  # pylint: disable=unused-argument
    """Replaces the pool class with mocks and records every pool that is constructed."""
    pools: list[AsyncMock] = []

    def create_pool(**kwargs) -> AsyncMock:
        pool = AsyncMock()
        pool.kwargs = kwargs
        pools.append(pool)
        return pool

    monkeypatch.setattr(setup, "AsyncConnectionPool", create_pool)
    return pools


@pytest.mark.asyncio
async def test_setup_fails_without_identity_block_and_opens_no_pool(tmp_path: Path, constructed_pools: list[AsyncMock]) -> None:
    with pytest.raises(ValueError, match="options:identity_database"):
        await _setup_from_file(tmp_path, {"database": SEAD_OPTIONS})

    assert not constructed_pools


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["host", "port", "dbname", "user"])
async def test_setup_fails_on_empty_identity_field(tmp_path: Path, constructed_pools: list[AsyncMock], field: str) -> None:
    options = {"database": SEAD_OPTIONS, "identity_database": {**IDENTITY_OPTIONS, field: ""}}

    with pytest.raises(ValueError, match=f"options:identity_database.*{field}"):
        await _setup_from_file(tmp_path, options)

    assert not constructed_pools


@pytest.mark.asyncio
async def test_setup_opens_both_pools_and_logs_the_identity_database(
    tmp_path: Path, constructed_pools: list[AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    messages: list[str] = []
    monkeypatch.setattr(setup.logger, "info", messages.append)

    await _setup_from_file(tmp_path, {"database": SEAD_OPTIONS, "identity_database": {**IDENTITY_OPTIONS, "pool_timeout": 3.0}})

    cfg = setup.get_config_provider().get_config()
    sead_pool, identity_pool = constructed_pools
    assert cfg.get("runtime:connection_pool") is sead_pool
    assert cfg.get("runtime:identity_connection_pool") is identity_pool
    assert "sead-host" in cfg.get("runtime:dsn")
    identity_pool.wait.assert_awaited_once_with(timeout=3.0)
    assert [m for m in messages if "identities" in m] == ["Connected to identity database 'identities' at id-host:5433 as user 'writer'"]
    assert not [m for m in messages if "secret" in m]


@pytest.mark.asyncio
async def test_setup_closes_both_pools_when_the_identity_database_is_unreachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reset_store_and_provider  # pylint: disable=unused-argument
) -> None:
    sead_pool = AsyncMock()
    real_pool_class = setup.AsyncConnectionPool
    identity_pools: list[Any] = []

    def create_pool(**kwargs):
        if "sead-host" in kwargs["conninfo"]:
            return sead_pool
        identity_pools.append(real_pool_class(**kwargs))
        return identity_pools[-1]

    monkeypatch.setattr(setup, "AsyncConnectionPool", create_pool)
    unreachable = {**IDENTITY_OPTIONS, "host": "127.0.0.1", "port": 1, "pool_timeout": 1}

    with pytest.raises(RuntimeError, match="identity database 'identities' at 127.0.0.1:1") as error:
        await _setup_from_file(tmp_path, {"database": SEAD_OPTIONS, "identity_database": unreachable})

    assert "secret" not in str(error.value)
    sead_pool.close.assert_awaited_once()
    assert identity_pools[0].closed


@pytest.mark.asyncio
async def test_shutdown_closes_both_pools(provider_with_config: Config) -> None:
    sead_pool, _ = _mock_pool()
    identity_pool, _ = _mock_pool()
    provider_with_config.update({"runtime:connection_pool": sead_pool, "runtime:identity_connection_pool": identity_pool})

    await setup.shutdown_connection_pool()

    sead_pool.close.assert_awaited_once()
    identity_pool.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_shutdown_without_pools_returns(provider_with_config: Config) -> None:  # pylint: disable=unused-argument
    await setup.shutdown_connection_pool()


def _classifier_config() -> dict[str, Any]:
    """Builds a classifier validation payload from the inline test table specifications.

    Every specification is kept, because scope columns resolve against parent
    entities that are not themselves marked for reconciliation.
    """
    specs: dict[str, Any] = yaml.safe_load((REPOSITORY_ROOT / "tests/config/config.yml").read_text(encoding="utf-8"))["table_specs"]
    table_specs: dict[str, Any] = {key: dict(table_spec) for key, table_spec in specs.items() if isinstance(table_spec, dict)}
    return {
        "table_specs": table_specs,
        "options": {"reconciliation": {"label_threshold": 0.30, "description_threshold": 0.50}},
        "llm": {"prompts": {"translation": "Translate from {source_lang} to {target_lang}: {context}"}},
    }


def _blank_id_column(config: dict[str, Any]) -> None:
    del config["table_specs"]["location_type"]["id_column"]


def _declare_properties(config: dict[str, Any]) -> None:
    config["table_specs"]["feature_type"]["properties"] = [{"id": "code", "name": "Code", "type": "string"}]


def _declare_property_settings(config: dict[str, Any]) -> None:
    config["table_specs"]["feature_type"]["property_settings"] = {"code": {"max": 10}}


def _weight_without_description_column(config: dict[str, Any]) -> None:
    config["table_specs"]["country"]["description_match_weight"] = 0.15


def _blank_label_column(config: dict[str, Any]) -> None:
    config["table_specs"]["feature_type"]["label_column"] = ""


def _unknown_details_column(config: dict[str, Any]) -> None:
    config["table_specs"]["feature_type"]["details_columns"] = ["missing_column"]


def _missing_threshold(config: dict[str, Any]) -> None:
    del config["options"]["reconciliation"]["label_threshold"]


def _zero_threshold(config: dict[str, Any]) -> None:
    config["options"]["reconciliation"]["description_threshold"] = 0


def _above_one_threshold(config: dict[str, Any]) -> None:
    config["options"]["reconciliation"]["label_threshold"] = 1.5


def _non_numeric_threshold(config: dict[str, Any]) -> None:
    config["options"]["reconciliation"]["description_threshold"] = "high"


def _unknown_scope_column(config: dict[str, Any]) -> None:
    config["table_specs"]["colour"]["scope_columns"] = ["missing_parent_id"]


def _lookup_description_weight(config: dict[str, Any]) -> None:
    config["table_specs"]["feature"]["description_match_weight"] = 0.15


def _lookup_without_label(config: dict[str, Any]) -> None:
    config["table_specs"]["feature"]["label_column"] = ""


@pytest.mark.parametrize(
    "mutation, expected_message",
    [
        (_unknown_scope_column, "missing_parent_id"),
        (_lookup_description_weight, "must not score descriptions"),
        (_lookup_without_label, "label_column"),
    ],
)
def test_validate_classifier_configuration_rejects_invalid_scoped_config(
    provider_with_config: Config, mutation, expected_message: str
) -> None:
    config_data: dict[str, Any] = _classifier_config()
    mutation(config_data)
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match=expected_message):
        validate_classifier_configuration()


def test_validate_classifier_configuration_accepts_valid_config(provider_with_config: Config) -> None:
    provider_with_config.update(_classifier_config())

    validate_classifier_configuration()


@pytest.mark.parametrize("prompt", ["Translate {text} into {target_lang}", "Translate {unknown}", "{", "", None])
def test_validate_classifier_configuration_rejects_invalid_translation_prompt(provider_with_config: Config, prompt: Any) -> None:
    config_data = _classifier_config()
    config_data["llm"]["prompts"]["translation"] = prompt
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match="llm.prompts.translation"):
        validate_classifier_configuration()


def test_unused_translation_prompt_is_not_required(provider_with_config: Config) -> None:
    config_data = _classifier_config()
    del config_data["table_specs"]["feature_type"]["translation"]
    del config_data["llm"]
    provider_with_config.update(config_data)

    validate_classifier_configuration()


@pytest.mark.parametrize(
    "translation",
    [
        None,
        {},
        {"source_languages": [], "context": "features", "label_hints": True},
        {"source_languages": ["sv", "sv"], "context": "features", "label_hints": True},
        {"source_languages": ["zz"], "context": "features", "label_hints": True},
        {"source_languages": ["en"], "context": "features", "label_hints": True},
        {"source_languages": ["sv"], "context": " ", "label_hints": True},
        {"source_languages": ["sv"], "context": "features", "label_hints": "yes"},
        {"source_languages": ["sv"], "context": "features", "label_hints": True, "extra": 1},
    ],
)
def test_validate_classifier_configuration_rejects_invalid_translation(provider_with_config: Config, translation: Any) -> None:
    config_data = _classifier_config()
    config_data["table_specs"]["feature_type"]["translation"] = translation
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match="feature_type"):
        validate_classifier_configuration()


def test_validate_classifier_configuration_rejects_translation_on_unmarked_type(provider_with_config: Config) -> None:
    config_data = _classifier_config()
    config_data["table_specs"]["bibliographic_reference"]["translation"] = config_data["table_specs"]["feature_type"]["translation"]
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match="bibliographic_reference"):
        validate_classifier_configuration()


def test_validate_classifier_configuration_rejects_target_as_source(provider_with_config: Config) -> None:
    config_data = _classifier_config()
    config_data["llm"]["translation_target_lang"] = "sv"
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match="target language"):
        validate_classifier_configuration()


def test_validate_classifier_configuration_accepts_second_marked_type(provider_with_config: Config) -> None:
    config_data = _classifier_config()
    config_data["table_specs"]["feature"]["translation"] = {
        "source_languages": ["sv"],
        "context": "features",
        "label_hints": False,
    }
    provider_with_config.update(config_data)

    assert "feature" in validate_classifier_configuration()


@pytest.mark.parametrize(
    "mutation, expected_message",
    [
        (_blank_label_column, "label_column"),
        (_blank_id_column, "id_column"),
        (_unknown_details_column, "details column"),
        (_declare_properties, "properties"),
        (_declare_property_settings, "property_settings"),
        (_weight_without_description_column, "description_column"),
        (_missing_threshold, "label_threshold"),
        (_zero_threshold, "description_threshold"),
        (_above_one_threshold, "label_threshold"),
        (_non_numeric_threshold, "description_threshold"),
    ],
)
def test_validate_classifier_configuration_rejects_invalid_config(provider_with_config: Config, mutation, expected_message: str) -> None:
    config_data: dict[str, Any] = _classifier_config()
    mutation(config_data)
    provider_with_config.update(config_data)

    with pytest.raises(ClassifierConfigurationError, match=expected_message):
        validate_classifier_configuration()


def test_record_selection_rejects_an_enabled_key_that_is_not_a_simple_classifier(provider_with_config: Config) -> None:
    """An enabled record type that is no longer marked fails configuration, not a request."""
    config_data: dict[str, Any] = _classifier_config()
    del config_data["table_specs"]["feature_type"]
    provider_with_config.update(config_data)
    provider_with_config.update({"options:record_selection": {"types": {"feature_type": {"search_supported": True}}}})

    with pytest.raises(RecordSelectionConfigurationError, match="feature_type"):
        validate_record_selection_configuration()


@pytest.mark.asyncio
async def test_startup_validates_classifier_configuration(monkeypatch: pytest.MonkeyPatch, provider_with_config: Config) -> None:
    provider_with_config.update(_classifier_config())

    async def fake_setup_config_store() -> None:
        return None

    async def fake_shutdown_connection_pool() -> None:
        return None

    monkeypatch.setattr(main, "setup_config_store", fake_setup_config_store)
    monkeypatch.setattr(main, "shutdown_connection_pool", fake_shutdown_connection_pool)

    async with main.lifespan(main.app):
        pass


@pytest.mark.asyncio
async def test_startup_fails_on_invalid_classifier_configuration(monkeypatch: pytest.MonkeyPatch, provider_with_config: Config) -> None:
    provider_with_config.update({"table_specs": {}, "options": {}})

    async def fake_setup_config_store() -> None:
        return None

    async def fake_shutdown_connection_pool() -> None:
        return None

    monkeypatch.setattr(main, "setup_config_store", fake_setup_config_store)
    monkeypatch.setattr(main, "shutdown_connection_pool", fake_shutdown_connection_pool)

    with pytest.raises(ClassifierConfigurationError):
        async with main.lifespan(main.app):
            pass
