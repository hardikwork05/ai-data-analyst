"""Application settings.

All configuration is loaded from environment variables, with fallback to a
``.env`` file in the project root.  No configuration value is ever hard-coded
in application source code.

Usage::

    from app.core.settings import settings

    print(settings.PROJECT_NAME)

Adding a new configuration value
---------------------------------
1. Add the field to the ``Settings`` class with its type and default.
2. Document it in ``.env.example``.
3. Never provide a default for secrets -- the application must fail at startup
   if a required secret is absent.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application configuration loaded from environment variables.

    All fields map directly to environment variables (case-insensitive).
    Required fields with no default will raise a ``ValidationError`` at
    startup if the corresponding environment variable is not set.

    Fields typed as ``Literal[...]`` are validated against an explicit
    allowlist, so invalid values are caught immediately at startup rather
    than at the point of use.

    Attributes:
        PROJECT_NAME: Human-readable name shown in API docs and logs.
        PROJECT_SLUG: URL-safe project identifier.
        VERSION: Semantic version of the application.
        DESCRIPTION: Short description shown in the OpenAPI docs.
        API_V1_PREFIX: Route prefix for the v1 API. Default ``/api/v1``.
        ENVIRONMENT: Deployment environment identifier.
            Allowed values: ``development``, ``test``, ``production``.
        DEBUG: Enables debug mode.  Must be ``False`` in production.
        LOG_LEVEL: Python logging level.
            Allowed values: ``DEBUG``, ``INFO``, ``WARNING``, ``ERROR``,
            ``CRITICAL``.
        FRONTEND_URL: Base URL of the Next.js frontend.
            Used to configure CORS allowed origins.
        SECRET_KEY: Cryptographic secret used to sign JWT tokens.
            Generate with:
            ``python -c "import secrets; print(secrets.token_hex(32))"``
        DATABASE_URL: Async PostgreSQL connection string.
            Format: ``postgresql+asyncpg://user:password@host:port/dbname``
            Populated in T-003.
        POSTGRES_POOL_SIZE: SQLAlchemy connection pool size.
            Populated in T-003.
        POSTGRES_MAX_OVERFLOW: Maximum connections beyond the pool size.
            Populated in T-003.
        STORAGE_PROVIDER: Storage backend to use.
            Allowed values: ``local``, ``s3``, ``r2``.
            Populated in T-010.
        STORAGE_BASE_PATH: Root directory for local file storage.
            Only used when ``STORAGE_PROVIDER=local``.
            Populated in T-010.
        MAX_UPLOAD_SIZE_MB: Maximum allowed file upload size in megabytes.
            Populated in T-013.
        AWS_BUCKET_NAME: S3/R2 bucket name.  Populated in T-010.
        AWS_REGION: AWS region.  Populated in T-010.
        AWS_ACCESS_KEY_ID: AWS access key ID.  Populated in T-010.
        AWS_SECRET_ACCESS_KEY: AWS secret access key.  Populated in T-010.
        REDIS_URL: Redis connection URL.
            Used when Celery background processing is introduced.
        CELERY_BROKER_URL: Celery message broker URL.
        CELERY_RESULT_BACKEND: Celery result backend URL.
        LLM_PROVIDER: AI/LLM provider to use.
            Allowed values: ``gemini``, ``openai``, ``claude``, ``ollama``.
            Populated in Phase 5.
        GEMINI_API_KEY: API key for Google Gemini.
            Populated in Phase 5.
        OPENAI_API_KEY: API key for OpenAI (optional -- future provider).
            Populated in Phase 5.
        CLERK_SECRET_KEY: Clerk secret key for JWT verification.
            Populated in Phase 2.
        CLERK_PUBLISHABLE_KEY: Clerk publishable key.
            Populated in Phase 2.
        CLERK_JWT_ISSUER: Clerk JWT issuer URL.
            Populated in Phase 2.
        SENTRY_DSN: Sentry DSN for error tracking.  Optional.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Application
    # ------------------------------------------------------------------

    PROJECT_NAME: str = Field(
        default="AI Data Analyst",
        description="Human-readable application name.",
    )
    PROJECT_SLUG: str = Field(
        default="ai-data-analyst",
        description="URL-safe project identifier.",
    )
    VERSION: str = Field(
        default="0.1.0",
        description="Application semantic version.",
    )
    DESCRIPTION: str = Field(
        default=(
            "AI-powered analytics platform -- upload datasets, generate dashboards, "
            "chat with your data, and produce business reports."
        ),
        description="Short description shown in the OpenAPI docs.",
    )
    API_V1_PREFIX: str = Field(
        default="/api/v1",
        description="Route prefix for the v1 API.",
    )
    ENVIRONMENT: Literal["development", "test", "production"] = Field(
        default="development",
        description="Deployment environment. One of: development, test, production.",
    )
    DEBUG: bool = Field(
        default=False,
        description="Enable debug mode. Must be False in production.",
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description=(
            "Python logging level. "
            "One of: DEBUG, INFO, WARNING, ERROR, CRITICAL."
        ),
    )

    # ------------------------------------------------------------------
    # Security
    # ------------------------------------------------------------------

    SECRET_KEY: str = Field(
        description=(
            "Cryptographic secret for signing JWT tokens. "
            "Generate with: "
            'python -c "import secrets; print(secrets.token_hex(32))"'
        ),
    )

    # ------------------------------------------------------------------
    # CORS
    # ------------------------------------------------------------------

    FRONTEND_URL: str = Field(
        default="http://localhost:3000",
        description="Base URL of the Next.js frontend. Used for CORS configuration.",
    )

    # ------------------------------------------------------------------
    # Database -- populated in T-003
    # ------------------------------------------------------------------

    DATABASE_URL: str = Field(
        default="",
        description=(
            "Async PostgreSQL connection string. "
            "Format: postgresql+asyncpg://user:password@host:port/dbname. "
            "Populated in T-003."
        ),
    )
    POSTGRES_POOL_SIZE: int = Field(
        default=5,
        description="SQLAlchemy connection pool size. Populated in T-003.",
    )
    POSTGRES_MAX_OVERFLOW: int = Field(
        default=10,
        description=(
            "Maximum connections beyond the pool size. Populated in T-003."
        ),
    )

    # ------------------------------------------------------------------
    # Storage -- populated in T-010
    # ------------------------------------------------------------------

    STORAGE_PROVIDER: Literal["local", "s3", "r2"] = Field(
        default="local",
        description="Storage backend. One of: local, s3, r2. Populated in T-010.",
    )
    STORAGE_BASE_PATH: str = Field(
        default="./data/uploads",
        description=(
            "Root directory for local file storage. "
            "Only used when STORAGE_PROVIDER=local. "
            "Populated in T-010."
        ),
    )
    MAX_UPLOAD_SIZE_MB: int = Field(
        default=50,
        description=(
            "Maximum allowed file upload size in megabytes. "
            "Populated in T-013."
        ),
    )

    # ------------------------------------------------------------------
    # AWS / S3 -- populated in T-010
    # ------------------------------------------------------------------

    AWS_BUCKET_NAME: str = Field(
        default="",
        description="S3/R2 bucket name. Populated in T-010.",
    )
    AWS_REGION: str = Field(
        default="us-east-1",
        description="AWS region. Populated in T-010.",
    )
    AWS_ACCESS_KEY_ID: str = Field(
        default="",
        description="AWS access key ID. Populated in T-010.",
    )
    AWS_SECRET_ACCESS_KEY: str = Field(
        default="",
        description="AWS secret access key. Populated in T-010.",
    )

    # ------------------------------------------------------------------
    # Redis & Celery -- populated when background processing scales
    # ------------------------------------------------------------------

    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description=(
            "Redis connection URL. "
            "Populated when Celery background processing is introduced."
        ),
    )
    CELERY_BROKER_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Celery message broker URL.",
    )
    CELERY_RESULT_BACKEND: str = Field(
        default="redis://localhost:6379/0",
        description="Celery result backend URL.",
    )

    # ------------------------------------------------------------------
    # Authentication -- populated in Phase 2
    # ------------------------------------------------------------------

    CLERK_SECRET_KEY: str = Field(
        default="",
        description="Clerk secret key for JWT verification. Populated in Phase 2.",
    )
    CLERK_PUBLISHABLE_KEY: str = Field(
        default="",
        description="Clerk publishable key. Populated in Phase 2.",
    )
    CLERK_JWT_ISSUER: str = Field(
        default="",
        description="Clerk JWT issuer URL. Populated in Phase 2.",
    )

    # ------------------------------------------------------------------
    # AI / LLM -- populated in Phase 5
    # ------------------------------------------------------------------

    LLM_PROVIDER: Literal["gemini", "openai", "claude", "ollama"] = Field(
        default="gemini",
        description=(
            "AI provider. One of: gemini, openai, claude, ollama. "
            "Populated in Phase 5."
        ),
    )
    GEMINI_API_KEY: str = Field(
        default="",
        description="Google Gemini API key. Populated in Phase 5.",
    )
    OPENAI_API_KEY: str = Field(
        default="",
        description=(
            "OpenAI API key (optional, future provider). Populated in Phase 5."
        ),
    )

    # ------------------------------------------------------------------
    # Monitoring -- optional
    # ------------------------------------------------------------------

    SENTRY_DSN: str = Field(
        default="",
        description="Sentry DSN for error tracking. Optional.",
    )


# ---------------------------------------------------------------------------
# Module-level singleton
#
# Import this instance throughout the application:
#   from app.core.settings import settings
# ---------------------------------------------------------------------------

settings = Settings()
