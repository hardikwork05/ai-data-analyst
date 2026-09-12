"""SQLAlchemy async session factory.

This module provides the async database engine and the ``AsyncSessionLocal``
session factory used throughout the application.

The ``get_db`` async generator is a FastAPI dependency that yields a database
session per request and ensures it is properly closed when the request ends.

Implementation status
---------------------
Implemented in T-003 (Docker Compose & Database Setup).

When implemented, this module will:
* Create an async SQLAlchemy engine from ``settings.DATABASE_URL``.
* Provide ``AsyncSessionLocal`` for use in background tasks.
* Provide ``get_db()`` as a FastAPI ``Depends`` target.

Usage (once implemented)::

    from app.db.session import get_db
    from fastapi import Depends
    from sqlalchemy.ext.asyncio import AsyncSession

    async def my_route(db: AsyncSession = Depends(get_db)):
        ...
"""

from __future__ import annotations

# TODO T-003: implement async engine and session factory
#
# from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
# from app.core.settings import settings
#
# engine = create_async_engine(
#     settings.DATABASE_URL,
#     echo=settings.DEBUG,
#     pool_pre_ping=True,
# )
#
# AsyncSessionLocal = async_sessionmaker(
#     bind=engine,
#     class_=AsyncSession,
#     expire_on_commit=False,
# )
#
# async def get_db() -> AsyncGenerator[AsyncSession, None]:
#     async with AsyncSessionLocal() as session:
#         try:
#             yield session
#         finally:
#             await session.close()
