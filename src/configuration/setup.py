import os
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from contextvars import ContextVar
from typing import AsyncIterator

import dotenv
import psycopg
from loguru import logger
from psycopg_pool import AsyncConnectionPool

from src.utility import configure_logging, create_db_uri

from .interface import ConfigLike
from .provider import ConfigStore, get_config_provider

dotenv.load_dotenv(dotenv_path=os.getenv("ENV_FILE", ".env"))

_ACTIVE_CONNECTION: ContextVar[psycopg.AsyncConnection | None] = ContextVar("active_database_connection", default=None)
_ACTIVE_IDENTITY_CONNECTION: ContextVar[psycopg.AsyncConnection | None] = ContextVar("active_identity_connection", default=None)

_POOL_KEY = "runtime:connection_pool"
_IDENTITY_POOL_KEY = "runtime:identity_connection_pool"
_REQUIRED_IDENTITY_FIELDS: tuple[str, ...] = ("host", "port", "dbname", "user")


async def setup_config_store(
    filename: str | None = None,
    force: bool = False,
    env_prefix="SEAD_AUTHORITY",
    env_filename=".env",
    db_opts_path: str | None = "options:database",
    identity_db_opts_path: str | None = "options:identity_database",
) -> None:
    """Loads the configuration and opens the SEAD and identity connection pools.

    A missing SEAD database block only logs a warning. A missing or incomplete
    identity database block, or an identity database that cannot be reached,
    raises an error. The SEAD settings are never used in place of the identity
    settings.
    """

    config_file: str | None = filename or os.getenv("CONFIG_FILE", "config.yml")

    store: ConfigStore = ConfigStore.get_instance()

    if store.is_configured() and not force:
        return

    store.configure_context(source=config_file, env_filename=env_filename, env_prefix=env_prefix)
    assert store.is_configured(), "Config Store failed to configure properly"

    cfg: ConfigLike | None = store.config()
    if not cfg:
        raise ValueError("Config Store did not return a config")

    cfg.update({"runtime:config_file": config_file, "runtime:env_file": env_filename})

    # FIXME: This should be done elsewhere  #  pylint: disable=fixme
    configure_logging(cfg.get("logging") or {})

    if identity_db_opts_path:
        _check_identity_database_options(cfg, identity_db_opts_path)

    if db_opts_path:
        if not cfg.get(db_opts_path):
            logger.warning(f"Database options not found in default config at path '{db_opts_path}'")
        else:
            await _setup_connection_pool(cfg, db_opts_path=db_opts_path)

    if identity_db_opts_path:
        await _setup_identity_connection_pool(cfg, identity_db_opts_path)

    logger.info("Config Store initialized successfully.")


def _check_identity_database_options(cfg: ConfigLike, db_opts_path: str) -> None:
    """Raises ValueError if the identity database block is absent or incomplete.

    Empty fields are rejected because libpq would fill them with its own
    defaults, for example when an environment variable is not set.
    """
    db_config = cfg.get(db_opts_path)
    if not db_config:
        raise ValueError(f"'{db_opts_path}' is not configured. The service needs an identity database.")

    missing: list[str] = [field for field in _REQUIRED_IDENTITY_FIELDS if not str(db_config.get(field) or "").strip()]
    if missing:
        raise ValueError(f"'{db_opts_path}' has no value for: {', '.join(missing)}")


async def _setup_identity_connection_pool(cfg: ConfigLike, db_opts_path: str) -> None:
    """Opens the identity pool. Closes all pools and raises if it cannot be opened."""
    db_config = cfg.get(db_opts_path)
    target = f"'{db_config['dbname']}' at {db_config['host']}:{db_config['port']}"

    try:
        await _setup_connection_pool(cfg, db_opts_path=db_opts_path, pool_key=_IDENTITY_POOL_KEY, dsn_key=None)
    except Exception as e:
        await _close_pools(cfg)
        raise RuntimeError(f"Could not connect to identity database {target}") from e

    logger.info(f"Connected to identity database {target} as user '{db_config['user']}'")


async def _setup_connection_pool(
    cfg: ConfigLike, db_opts_path: str, pool_key: str = _POOL_KEY, dsn_key: str | None = "runtime:dsn"
) -> None:
    """Create and configure async connection pool"""
    db_config = cfg.get(db_opts_path)

    # Extract pool-specific settings
    pool_min_size: int = db_config.get("pool_min_size", 2)
    pool_max_size: int = db_config.get("pool_max_size", 10)
    pool_timeout: float = db_config.get("pool_timeout", 30.0)

    # Filter out pool settings from connection parameters
    conn_params = {k: v for k, v in db_config.items() if k not in ("pool_min_size", "pool_max_size", "pool_timeout")}

    dsn: str = create_db_uri(**conn_params)

    if not dsn:
        raise ValueError("Database DSN is not configured properly")

    logger.info(f"Creating connection pool (min={pool_min_size}, max={pool_max_size}, timeout={pool_timeout}s)")

    pool = AsyncConnectionPool(
        conninfo=dsn,
        min_size=pool_min_size,
        max_size=pool_max_size,
        timeout=pool_timeout,
        open=False,  # Don't open in constructor (deprecated)
    )

    # Explicitly open the pool
    try:
        await pool.open()
        await pool.wait(timeout=pool_timeout)
    except Exception:
        await pool.close()
        raise

    cfg.update({pool_key: pool})
    if dsn_key:
        cfg.update({dsn_key: dsn})

    logger.info("Database connection pool initialized successfully")


@asynccontextmanager
async def _pooled_connection(
    pool_key: str, active: ContextVar[psycopg.AsyncConnection | None], missing_pool_message: str
) -> AsyncIterator[psycopg.AsyncConnection]:
    """Yields a connection from one pool and commits or rolls back its transaction.

    A nested call for the same pool gets the active connection of that pool.
    """
    active_connection = active.get()
    if active_connection is not None:
        yield active_connection
        return

    cfg: ConfigLike = get_config_provider().get_config()
    if not cfg:
        raise ValueError("Config Store is not configured")

    pool: AsyncConnectionPool | None = cfg.get(pool_key)
    if not pool:
        raise ValueError(missing_pool_message)

    async with pool.connection() as conn:
        token = active.set(conn)
        try:
            yield conn
            # Auto-commit on success
            await conn.commit()
        except Exception as e:
            # Auto-rollback on error
            await conn.rollback()
            logger.exception(f"Database transaction error, rolled back: {e}")
            raise
        finally:
            active.reset(token)


def get_connection() -> AbstractAsyncContextManager[psycopg.AsyncConnection]:
    """Get a SEAD database connection from the pool with automatic transaction management

    Usage:
        async with get_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT ...")
                result = await cur.fetchall()
            # Transaction auto-commits on success, rolls back on exception

    Nested calls reuse the active connection; only the outer context commits
    or rolls back the transaction.
    """
    return _pooled_connection(_POOL_KEY, _ACTIVE_CONNECTION, "Connection pool not initialized")


def get_identity_connection() -> AbstractAsyncContextManager[psycopg.AsyncConnection]:
    """Get an identity database connection, for the `sead_identity` schema

    Works like get_connection(), but uses the identity database pool. Its
    transaction is separate from a SEAD database transaction.
    """
    return _pooled_connection(_IDENTITY_POOL_KEY, _ACTIVE_IDENTITY_CONNECTION, "Identity connection pool not initialized")


async def _close_pools(cfg: ConfigLike) -> None:
    """Closes the SEAD and identity connection pools that exist."""
    for pool_key, name in ((_POOL_KEY, "database"), (_IDENTITY_POOL_KEY, "identity database")):
        pool: AsyncConnectionPool | None = cfg.get(pool_key)
        if pool:
            logger.info(f"Closing {name} connection pool...")
            await pool.close()
            logger.info(f"Closed {name} connection pool")


async def shutdown_connection_pool() -> None:
    """Close the SEAD and identity connection pools gracefully"""
    await _close_pools(get_config_provider().get_config())
