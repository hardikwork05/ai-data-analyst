"""Background task functions.

All task functions in this module follow the same interface contract so they
can be executed by either FastAPI ``BackgroundTasks`` (MVP) or Celery
(introduced in a future phase) without any changes to business logic.

Interface contract
------------------
Every task function in this module MUST:

1. Be a plain ``async`` function — no FastAPI-specific dependencies injected
   via ``Depends``.
2. Accept only primitive, JSON-serialisable arguments (``str``, ``int``,
   ``UUID`` serialised as ``str``, etc.) so they are compatible with Celery
   task signatures.
3. Create their own database sessions using ``AsyncSessionLocal`` (not rely on
   a request-scoped session passed in from a route handler).
4. Handle their own exceptions — update the relevant resource to a ``failed``
   status and log the error rather than propagating to the caller.
5. Be idempotent where possible — safe to retry on failure.

Usage with FastAPI BackgroundTasks (current)::

    from fastapi import BackgroundTasks
    from app.background.tasks import run_ingestion

    @router.post("/datasets/upload")
    async def upload(background_tasks: BackgroundTasks, ...):
        background_tasks.add_task(run_ingestion, str(dataset_id))

Usage with Celery (future — no code changes needed in this module)::

    from app.background.tasks import run_ingestion
    run_ingestion.delay(str(dataset_id))

Implementation status
---------------------
Task functions are added in later tickets:
* T-015: ``run_ingestion`` — parse uploaded file, extract metadata.
* T-017: ``run_profiling`` — compute dataset profile statistics.
* T-018: ``run_ai_insights`` — generate AI insights from profile.
* T-022: ``run_report_generation`` — build and render PDF report.
"""

from __future__ import annotations

# Task functions are implemented in their respective tickets.
# This file will grow as features are added.
#
# Example structure (T-015):
#
# import logging
# from uuid import UUID
#
# logger = logging.getLogger(__name__)
#
# async def run_ingestion(dataset_id: str) -> None:
#     """Parse an uploaded dataset file and extract metadata.
#
#     Args:
#         dataset_id: String UUID of the Dataset record to process.
#     """
#     from app.db.session import AsyncSessionLocal
#     async with AsyncSessionLocal() as db:
#         ...