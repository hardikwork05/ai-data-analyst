"""Workforce workspace endpoints.

Demo identity: every call carries ``as_user`` (a user id). There are no passwords here; a real
deployment would authenticate first and take the id from the session, and the permission checks
in the service would stay exactly as they are.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.services.workforce import NotFound, PermissionDenied, get_workplace

router = APIRouter(prefix="/workforce")
_PAGE = Path(__file__).resolve().parents[2] / "static" / "workforce.html"


def _run(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


class CheckinIn(BaseModel):
    mood: int = Field(ge=1, le=5)
    workload: int = Field(ge=1, le=5)
    done_today: str = Field(default="", max_length=500)
    blocker: str = Field(default="", max_length=300)
    metrics: dict[str, float] = Field(default_factory=dict)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    assignee_id: int
    due_in_days: int = Field(default=3, ge=0, le=60)
    priority: str = "normal"


class TaskPatch(BaseModel):
    status: str


class MessageIn(BaseModel):
    channel: str
    text: str = Field(min_length=1, max_length=500)


class EmployeeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = "employee"
    job_role: str
    team: str = Field(min_length=1, max_length=40)
    manager_id: int | None = None


class EmployeePatch(BaseModel):
    name: str | None = None
    job_role: str | None = None
    team: str | None = None
    manager_id: int | None = None
    active: bool | None = None


class InjectIn(BaseModel):
    team: str


@router.get("/app", response_class=HTMLResponse)
async def app_page() -> HTMLResponse:
    return HTMLResponse(_PAGE.read_text(encoding="utf-8"))


@router.get("/state")
async def state(as_user: int) -> dict[str, Any]:
    w = get_workplace()

    def build() -> dict[str, Any]:
        me = w.me(as_user)
        notes = w.notifications(as_user)
        out = {
            "today": w.today,
            "me": me,
            "metrics": w.metrics(as_user),
            "alerts": w.alerts(as_user),
            "tasks": w.tasks(as_user),
            "notifications": notes,
            "unread": w.unread_count(as_user),
            "channels": w.channels(as_user),
            "directory": w.directory(as_user),
        }
        if me["user"]["role"] == "admin":
            out["private_threads"] = w.private_threads(as_user)
        return out

    return _run(build)


@router.post("/checkin")
async def checkin(body: CheckinIn, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().submit_checkin(
        as_user, body.mood, body.workload, body.done_today, body.blocker, body.metrics))


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(body: TaskIn, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().create_task(
        as_user, body.title, body.assignee_id, body.due_in_days, body.priority))


@router.patch("/tasks/{task_id}")
async def patch_task(task_id: int, body: TaskPatch, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().update_task(as_user, task_id, body.status))


@router.get("/messages")
async def messages(as_user: int, channel: str) -> list[dict[str, Any]]:
    return _run(lambda: get_workplace().messages(as_user, channel))


@router.post("/messages", status_code=status.HTTP_201_CREATED)
async def send(body: MessageIn, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().send_message(as_user, body.channel, body.text))


@router.post("/notifications/read")
async def read_all(as_user: int) -> dict[str, bool]:
    _run(lambda: get_workplace().mark_read(as_user))
    return {"ok": True}


@router.post("/employees", status_code=status.HTTP_201_CREATED)
async def add_employee(body: EmployeeIn, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().add_employee(
        as_user, body.name, body.role, body.job_role, body.team, body.manager_id))


@router.patch("/employees/{uid}")
async def patch_employee(uid: int, body: EmployeePatch, as_user: int) -> dict[str, Any]:
    return _run(lambda: get_workplace().update_employee(as_user, uid, **body.model_dump(exclude_none=True)))


@router.get("/audit")
async def audit(as_user: int) -> list[dict[str, Any]]:
    return _run(lambda: get_workplace().audit_log(as_user))


@router.post("/advance")
async def advance(as_user: int) -> dict[str, str]:
    """The daily data update: simulate the next working day, then run every alert rule."""
    _run(lambda: get_workplace().user(as_user))
    return {"today": get_workplace().advance_day()}


@router.post("/inject")
async def inject(body: InjectIn, as_user: int) -> dict[str, str]:
    w = get_workplace()
    if _run(lambda: w.user(as_user))["role"] != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the admin can run scenarios")
    _run(lambda: w.inject(body.team))
    return {"injected": body.team}


@router.post("/reset")
async def reset(as_user: int) -> dict[str, str]:
    if _run(lambda: get_workplace().user(as_user))["role"] != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the admin can reset the demo")
    return {"today": get_workplace(reset=True).today}
