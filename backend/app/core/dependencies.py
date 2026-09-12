"""FastAPI dependency injection providers.

Shared ``Depends()`` targets used across multiple route handlers are defined
here.  Keeping them in one module prevents circular imports and makes the
dependency graph easy to follow.

Design principle
----------------
Dependencies must be pure functions or async generators.  They must not
contain business logic — they only resolve and provide objects (sessions,
authenticated users, tenant contexts) to route handlers and services.

Implementation status
---------------------
Dependencies are added as their supporting infrastructure is implemented:

* T-003 — ``get_db() -> AsyncSession`` (requires database engine)
* T-006 — ``get_current_user() -> User`` (requires JWT verification)
* T-008 — ``get_tenant_context() -> TenantContext`` (requires org membership)

Usage (once implemented)::

    from fastapi import Depends
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.core.dependencies import get_db, get_current_user

    @router.get("/resource")
    async def my_handler(
        db: AsyncSession = Depends(get_db),
        current_user: User = Depends(get_current_user),
    ) -> ResourceResponse:
        ...
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# T-003: get_db
# ---------------------------------------------------------------------------
# async def get_db() -> AsyncGenerator[AsyncSession, None]:
#     """Yield an async database session for the duration of the request.
#
#     Yields:
#         An ``AsyncSession`` bound to the request lifecycle.
#     """
#     from app.db.session import AsyncSessionLocal
#     async with AsyncSessionLocal() as session:
#         try:
#             yield session
#         finally:
#             await session.close()

# ---------------------------------------------------------------------------
# T-006: get_current_user
# ---------------------------------------------------------------------------
# async def get_current_user(
#     token: str = Depends(oauth2_scheme),
#     db: AsyncSession = Depends(get_db),
# ) -> User:
#     """Decode the JWT and return the authenticated User.
#
#     Args:
#         token: Bearer token from the Authorization header.
#         db: Injected database session.
#
#     Returns:
#         The authenticated User ORM instance.
#
#     Raises:
#         HTTPException: 401 if the token is missing, invalid, or expired.
#     """
#     ...

# ---------------------------------------------------------------------------
# T-008: get_tenant_context
# ---------------------------------------------------------------------------
# async def get_tenant_context(
#     current_user: User = Depends(get_current_user),
#     db: AsyncSession = Depends(get_db),
# ) -> TenantContext:
#     """Resolve the active organization for the authenticated user.
#
#     Args:
#         current_user: The authenticated user (injected).
#         db: Injected database session.
#
#     Returns:
#         A ``TenantContext`` containing organization_id, user_id, and role.
#
#     Raises:
#         HTTPException: 403 if the user has no organization membership.
#     """
#     ...
