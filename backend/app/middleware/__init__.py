"""Middleware package.

All custom ASGI middleware implementations live here and are imported by
``app.main`` for registration on the FastAPI application.

Middleware execution order
--------------------------
Middleware is registered in reverse order in FastAPI/Starlette — the last
registered middleware runs first on incoming requests.  In ``app.main`` the
registration order is::

    add_middleware(RequestIDMiddleware)   # runs second (inner)
    add_middleware(CORSMiddleware)        # runs first (outermost)

Adding new middleware
---------------------
1. Create the implementation module in ``app/middleware/<name>.py``.
2. Import and expose it here in ``__init__.py``.
3. Register it in ``app.main._register_middleware``.
"""

from __future__ import annotations

from app.middleware.request_id import RequestIDMiddleware

__all__ = ["RequestIDMiddleware"]
