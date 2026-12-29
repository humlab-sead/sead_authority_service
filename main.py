from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

# Force import of strategies to register them
from src.api.caller_auth import CallerAuthMiddleware, CallerPolicy
from src.api.identity_router import identity_router
from src.api.router import router
from src.configuration import ConfigProvider, get_config_provider, setup_config_store, shutdown_connection_pool
from src.record_selection import validate_record_selection_configuration
from src.strategies.configured_classifier import initialize_classifiers


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    try:
        logger.info("Starting up application...")
        await setup_config_store()
        application.state.caller_policy = CallerPolicy.from_config()

        # Verify configuration is working
        provider: ConfigProvider = get_config_provider()
        if not provider.is_configured():
            raise RuntimeError("Configuration setup failed")

        initialize_classifiers()
        validate_record_selection_configuration()

        logger.info("Application startup completed successfully")

    except Exception as e:
        logger.error(f"Failed to start application: {e}")
        raise

    try:
        yield
    finally:
        try:
            if get_config_provider().is_configured():
                await shutdown_connection_pool()
        except Exception as e:  # pylint: disable=broad-except
            logger.error(f"Error closing database connection pool: {e}")


app = FastAPI(title="SEAD Entity Reconciliation Service", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
# Added last, so that it runs first: a refused request reaches nothing else.
app.add_middleware(CallerAuthMiddleware)

app.include_router(router)
app.include_router(identity_router)
