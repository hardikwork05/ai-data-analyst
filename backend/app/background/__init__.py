"""Background task functions.

All functions in this package are plain async functions compatible with
both FastAPI BackgroundTasks (MVP) and Celery (future). Functions must:
  - Accept only primitive/serializable arguments
  - Create their own database sessions
  - Never import FastAPI-specific objects
"""
