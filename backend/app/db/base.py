"""SQLAlchemy declarative base.

This module defines the ``Base`` class that all SQLAlchemy ORM models must
inherit from.  It is kept separate from the session factory to avoid circular
imports (models import Base; session imports models for Alembic autogenerate).

Implementation status
---------------------
Implemented in T-003 (Docker Compose & Database Setup).

When implemented, this module will:
* Create a ``DeclarativeBase`` subclass.
* Import all ORM model modules so that Alembic ``autogenerate`` can detect
  schema changes.

Usage (once implemented)::

    from app.db.base import Base
    from sqlalchemy.orm import Mapped, mapped_column

    class MyModel(Base):
        __tablename__ = "my_table"
        id: Mapped[int] = mapped_column(primary_key=True)
"""

from __future__ import annotations

# TODO T-003: implement SQLAlchemy declarative base
# from sqlalchemy.orm import DeclarativeBase
#
# class Base(DeclarativeBase):
#     pass
#
# Import all models below so Alembic autogenerate detects them:
# from app.models import user, organization, dataset  # noqa: F401
