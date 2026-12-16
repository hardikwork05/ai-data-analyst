"""API version 1 router.

All v1 route handlers are registered here and then mounted on the main
FastAPI application in ``app.main._register_routers`` under the prefix
defined by ``settings.API_V1_PREFIX`` (default: ``/api/v1``).

Adding a new resource
---------------------
1. Create the handler module at ``app/api/v1/<resource>.py``.
2. Define a module-level ``router = APIRouter()`` in that module.
3. Import the router below and include it::

       from app.api.v1.health import router as health_router
from app.api.v1.workforce import router as workforce_router
       api_v1_router.include_router(health_router, tags=["Health"])

Implementation status
---------------------
* T-001 -- router created, no routes registered yet.
* T-004 -- health check endpoint added.
* T-007 -- authentication endpoints (register, login, /me) added.
* Subsequent tickets add datasets, dashboards, chat, and reports.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.copilot import router as copilot_router
from app.api.v1.datasets import router as datasets_router
from app.api.v1.health import router as health_router
from app.api.v1.workforce import router as workforce_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router, tags=["Health"])
api_v1_router.include_router(datasets_router, tags=["Datasets"])
api_v1_router.include_router(copilot_router, tags=["Copilot"])
api_v1_router.include_router(workforce_router, tags=["Workforce"])
