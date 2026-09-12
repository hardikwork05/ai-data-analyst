"""Smoke tests — T-001: Project scaffolding.

These tests verify the minimal baseline established in T-001:
* The FastAPI application factory runs without error.
* Application settings load correctly from the environment.
* Project metadata (title, version) is exposed correctly.

No API endpoints, database connections, or external services are involved.
All tests in this module must pass with zero infrastructure (no DB, no Redis,
no LLM API keys).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient


class TestApplicationFactory:
    """Tests for the create_app factory function."""

    def test_create_app_returns_fastapi_instance(self, app_instance: FastAPI) -> None:
        """create_app() must return a FastAPI instance without raising.

        Args:
            app_instance: Injected by the session-scoped conftest fixture.
        """
        assert isinstance(app_instance, FastAPI)

    def test_application_has_correct_title(self, app_instance: FastAPI) -> None:
        """The application title must match the PROJECT_NAME setting.

        Args:
            app_instance: Injected by the session-scoped conftest fixture.
        """
        assert app_instance.title == "AI Data Analyst"

    def test_application_has_version(self, app_instance: FastAPI) -> None:
        """The application version must be a non-empty string.

        Args:
            app_instance: Injected by the session-scoped conftest fixture.
        """
        assert app_instance.version
        assert isinstance(app_instance.version, str)
        assert len(app_instance.version) > 0

    def test_application_has_description(self, app_instance: FastAPI) -> None:
        """The application description must be a non-empty string.

        Args:
            app_instance: Injected by the session-scoped conftest fixture.
        """
        assert app_instance.description
        assert isinstance(app_instance.description, str)


class TestSettings:
    """Tests for the Settings class and module-level singleton."""

    def test_settings_import(self) -> None:
        """The settings singleton must be importable without error."""
        from app.core.settings import settings

        assert settings is not None

    def test_settings_project_name(self) -> None:
        """PROJECT_NAME must be set and non-empty.

        Args: None
        """
        from app.core.settings import settings

        assert settings.PROJECT_NAME
        assert isinstance(settings.PROJECT_NAME, str)

    def test_settings_version(self) -> None:
        """VERSION must be set and non-empty."""
        from app.core.settings import settings

        assert settings.VERSION
        assert isinstance(settings.VERSION, str)

    def test_settings_environment_is_valid(self) -> None:
        """ENVIRONMENT must be one of the expected values."""
        from app.core.settings import settings

        valid_environments = {"development", "test", "production"}
        assert settings.ENVIRONMENT in valid_environments

    def test_settings_secret_key_is_set(self) -> None:
        """SECRET_KEY must be present and non-empty.

        This confirms the .env file was loaded correctly.
        """
        from app.core.settings import settings

        assert settings.SECRET_KEY
        assert len(settings.SECRET_KEY) > 0


class TestMiddleware:
    """Tests for middleware registered on the application."""

    def test_request_id_header_present(self, client: TestClient) -> None:
        """Every response must include an X-Request-ID header.

        The RequestIDMiddleware is responsible for this behaviour.
        FastAPI returns 404 for unknown routes — that is fine for this test;
        we only care about the presence of the header.

        Args:
            client: Injected by the session-scoped conftest fixture.
        """
        response = client.get("/nonexistent-route-for-middleware-test")
        assert "x-request-id" in response.headers

    def test_request_id_is_uuid_format(self, client: TestClient) -> None:
        """The X-Request-ID header value must be a valid UUID4 string.

        Args:
            client: Injected by the session-scoped conftest fixture.
        """
        import uuid

        response = client.get("/nonexistent-route-for-uuid-test")
        request_id = response.headers.get("x-request-id", "")
        # Validate it parses as a UUID without raising
        parsed = uuid.UUID(request_id)
        assert str(parsed) == request_id
