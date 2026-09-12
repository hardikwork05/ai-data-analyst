"""Pytest configuration and shared fixtures.

This module is automatically loaded by pytest before any test module runs.
It provides:
* Shared fixtures available to all test modules.
* Global pytest configuration (e.g. async event loop settings).

Adding fixtures
---------------
Add new fixtures here only if they are shared across multiple test modules.
Module-specific fixtures belong in the test module itself or in a conftest.py
file within the relevant test subdirectory.

Current fixtures
----------------
* ``app_instance`` — returns a fresh FastAPI application created by the
  factory function.  Using the factory (rather than the module-level ``app``)
  ensures each test gets an isolated instance.
* ``client`` — provides a synchronous ``TestClient`` for HTTP-level tests.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture(scope="session")
def app_instance() -> FastAPI:
    """Create a FastAPI application instance for the test session.

    Using ``scope="session"`` means the application is created once and
    shared across all tests in the session.  Use ``scope="function"`` if
    a test needs a fresh instance with modified settings.

    Returns:
        A configured FastAPI application instance.
    """
    return create_app()


@pytest.fixture(scope="session")
def client(app_instance: FastAPI) -> TestClient:
    """Provide a synchronous HTTP test client.

    Args:
        app_instance: The FastAPI application instance (injected by pytest).

    Returns:
        A ``TestClient`` bound to the application instance.
    """
    return TestClient(app_instance, raise_server_exceptions=True)
