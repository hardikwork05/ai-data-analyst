"""Workforce workspace: employee data, tasks, check-ins, chat, alerts, dashboards.

Everything here is plain code and a SQLite database. Alerts come from fixed,
readable rules over the stored data; there is no model in the loop, so every
alert can be explained by pointing at the numbers behind it.
"""

from app.services.workforce.workplace import (
    NotFound,
    PermissionDenied,
    Workplace,
    get_workplace,
)

__all__ = ["NotFound", "PermissionDenied", "Workplace", "get_workplace"]
