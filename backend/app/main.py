"""FastAPI application factory.

This module is the entry point for the backend application.  It creates and
configures the ``FastAPI`` instance via the ``create_app`` factory function,
then exposes the module-level ``app`` object that uvicorn targets.

The factory pattern (rather than a bare module-level ``FastAPI()``) keeps the
application testable -- tests can call ``create_app()`` to get a fresh instance
without global-state side effects.

Design decisions
----------------
* Middleware is registered in ``create_app`` so it is applied in the correct
  order (outermost first): CORS -> Request-ID -> Routes.
* The ``lifespan`` context manager is the recommended FastAPI approach for
  startup/shutdown logic (replaces deprecated ``@app.on_event``).
* The global exception handler ensures that no stack trace is ever leaked to
  API consumers regardless of the exception type.
* Route handlers are registered on a versioned sub-router imported from
  ``app.api.v1.router``; ``main.py`` itself contains no route logic.
* ``ORJSONResponse`` is set as the default response class for faster
  JSON serialisation and correct handling of additional types (e.g. UUID,
  datetime) without custom encoders.
* Structured logging via ``structlog`` outputs human-readable console logs
  during development and is ready to switch to JSON output for production
  by changing ``ENVIRONMENT`` to ``production``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.core.settings import settings
from app.middleware import RequestIDMiddleware

# ---------------------------------------------------------------------------
# Structured logging
#
# ``make_filtering_bound_logger`` accepts a standard library integer log level.
# We resolve the level name from settings using ``logging.getLevelName`` which
# is the portable, version-stable way to convert a string like "INFO" -> 20.
#
# Development:  human-readable coloured console output via ConsoleRenderer.
# Production:   machine-readable JSON lines via JSONRenderer.
#               Switch by setting ENVIRONMENT=production in your .env file.
# ---------------------------------------------------------------------------

_log_level: int = logging.getLevelName(settings.LOG_LEVEL)
_is_development: bool = settings.ENVIRONMENT == "development"

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.dev.set_exc_info,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        (
            structlog.dev.ConsoleRenderer()
            if _is_development
            else structlog.processors.JSONRenderer()
        ),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(_log_level),
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

logger: structlog.BoundLogger = structlog.get_logger()


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown lifecycle.

    Startup tasks (e.g. database connection pool initialisation) will be added
    here in T-003.  Shutdown tasks (e.g. closing the pool) go after the
    ``yield``.

    Args:
        app: The FastAPI application instance.

    Yields:
        None -- control is yielded to the application for the duration of its
        lifetime.
    """
    logger.info(
        "application_starting",
        name=settings.PROJECT_NAME,
        version=settings.VERSION,
        environment=settings.ENVIRONMENT,
    )
    # TODO T-003: initialise async database engine here
    yield
    logger.info("application_stopping", name=settings.PROJECT_NAME)
    # TODO T-003: dispose async database engine here


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance.

    This factory function is the single place where the application is
    assembled.  It registers middleware, exception handlers, and routers.
    Call this function directly in tests to obtain a fresh application
    instance.

    Returns:
        A fully configured ``FastAPI`` instance ready to be served by
        uvicorn.
    """
    application = FastAPI(
        title=settings.PROJECT_NAME,
        description=settings.DESCRIPTION,
        version=settings.VERSION,
        debug=settings.DEBUG,
        lifespan=lifespan,
        # Use orjson for faster serialisation and correct UUID/datetime handling.
        default_response_class=ORJSONResponse,
        # Disable automatic redirect for trailing slashes -- be explicit.
        redirect_slashes=False,
        # OpenAPI docs available at /docs and /redoc in non-production envs.
        docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
        redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
    )

    _register_middleware(application)
    _register_exception_handlers(application)
    _register_routers(application)

    logger.debug("application_created")
    return application


def _register_middleware(application: FastAPI) -> None:
    """Register all middleware on the application.

    Middleware is applied in reverse registration order (last registered =
    outermost), so CORS is registered last to ensure it runs first on every
    incoming request.

    Args:
        application: The FastAPI instance to configure.
    """
    # Request ID -- attaches X-Request-ID to every request/response pair.
    application.add_middleware(RequestIDMiddleware)

    # CORS -- outermost layer so preflight requests are handled before auth.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )


def _register_exception_handlers(application: FastAPI) -> None:
    """Register global exception handlers.

    The catch-all handler ensures that no Python stack trace is ever included
    in an API response.  All errors are returned as structured JSON with a
    ``request_id`` for log correlation.

    Args:
        application: The FastAPI instance to configure.
    """

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request,
        exc: Exception,
    ) -> ORJSONResponse:
        """Handle any unhandled exception and return a structured JSON error.

        Args:
            request: The HTTP request that triggered the exception.
            exc: The unhandled exception.

        Returns:
            A 500 ``ORJSONResponse`` with error details and the request ID.
        """
        request_id = getattr(request.state, "request_id", "unknown")
        logger.exception(
            "unhandled_exception",
            request_id=request_id,
            exc_type=type(exc).__name__,
        )
        return ORJSONResponse(
            status_code=500,
            content={
                "error": "InternalServerError",
                "message": "An unexpected error occurred. Please try again later.",
                "request_id": request_id,
            },
        )


def _register_routers(application: FastAPI) -> None:
    """Mount versioned API routers on the application.

    The prefix is read from ``settings.API_V1_PREFIX`` (default ``/api/v1``)
    so it never appears as a hardcoded string.  Each API version gets its own
    router module.

    Args:
        application: The FastAPI instance to configure.
    """
    from app.api.v1.router import api_v1_router

    application.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)


# ---------------------------------------------------------------------------
# Module-level application instance
#
# uvicorn targets this object:
#   uv run uvicorn app.main:app --reload
# ---------------------------------------------------------------------------

app = create_app()
