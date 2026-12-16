"""AI COO / CSO copilot endpoints."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.services.copilot import synthetic
from app.services.copilot.brief import OllamaClient, build_brief
from app.services.copilot.company import DEMO_COMPANY, CompanyProfile
from app.services.copilot.facts import NotComputable
from app.services.copilot.live import INCIDENTS, REGIONS, get_engine
from app.services.copilot.schema import ColumnMap
from app.services.storage import datasets

router = APIRouter(prefix="/copilot")


class Scenario(BaseModel):
    category: str
    price_change_pct: float = Field(ge=-50, le=50)


class BriefRequest(BaseModel):
    #: {"name": ..., "targets": {"gross_margin_pct": {"value": 35, "direction": "at_least"}}, "goals": [...]}
    company: dict[str, Any] | None = None
    #: canonical name -> the column's real name, e.g. {"order_date": "Date of sale"}
    column_map: dict[str, str] | None = None
    scenarios: list[Scenario] | None = None
    #: Use a local Ollama model to write the summary (falls back safely if offline).
    use_llm: bool = False
    llm_model: str = "llama3.1"


@router.post("/demo", status_code=status.HTTP_201_CREATED)
async def load_demo() -> dict[str, Any]:
    """Load the synthetic demo company, with its planted problems, as a dataset."""
    frame, planted = synthetic.generate()
    dataset = datasets.put_frame(frame, "northwind_demo.csv")
    return {
        "dataset_id": dataset.id,
        "rows": int(len(frame)),
        "company": DEMO_COMPANY.name,
        "planted_issues": [p.__dict__ for p in planted],
    }


@router.post("/{dataset_id}/brief")
async def weekly_brief(dataset_id: str, payload: BriefRequest | None = None) -> dict[str, Any]:
    payload = payload or BriefRequest()
    try:
        dataset = datasets.get(dataset_id)
    except datasets.DatasetError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    company = CompanyProfile.from_dict(payload.company) if payload.company else DEMO_COMPANY
    scenarios = (
        [(s.category, s.price_change_pct) for s in payload.scenarios] if payload.scenarios is not None else None
    )
    try:
        brief = build_brief(
            dataset.frame,
            company=company,
            colmap=ColumnMap(payload.column_map or {}),
            llm=OllamaClient(model=payload.llm_model) if payload.use_llm else None,
            scenarios=scenarios,
        )
    except NotComputable as exc:
        # Same principle as the Q&A endpoint: say what is missing, never guess.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return brief.to_dict()


# --------------------------------------------------------------------------- #
# Live dashboard
# --------------------------------------------------------------------------- #

_DASHBOARD = Path(__file__).resolve().parents[2] / "static" / "live.html"


class TargetSpec(BaseModel):
    value: float
    direction: str = Field(pattern="^(at_least|at_most)$")


class TargetsRequest(BaseModel):
    targets: dict[str, TargetSpec]
    goals: list[str] | None = None


class InjectRequest(BaseModel):
    kind: str
    region: str
    days: int = Field(default=10, ge=3, le=21)


class WhatIfRequest(BaseModel):
    category: str
    price_change_pct: float = Field(ge=-50, le=50)


class CheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("/live/dashboard", response_class=HTMLResponse)
async def live_dashboard() -> HTMLResponse:
    return HTMLResponse(_DASHBOARD.read_text(encoding="utf-8"))


@router.get("/live/state")
async def live_state() -> dict[str, Any]:
    """Current snapshot without advancing time."""
    return await asyncio.to_thread(get_engine().snapshot)


@router.get("/live/stream")
async def live_stream(interval: float = 2.0, max_ticks: int | None = None) -> StreamingResponse:
    """Server-sent events: each message is a fresh snapshot after one simulated day."""
    interval = max(0.2, min(interval, 30.0))
    engine = get_engine()

    async def events():
        sent = 0
        while True:
            snap = await asyncio.to_thread(engine.tick)
            yield f"data: {json.dumps(snap)}\n\n"
            sent += 1
            if snap["finished"] or (max_ticks is not None and sent >= max_ticks):
                break
            await asyncio.sleep(interval)

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/live/reset")
async def live_reset() -> dict[str, Any]:
    return await asyncio.to_thread(lambda: get_engine(reset=True).snapshot())


@router.put("/live/company")
async def live_set_targets(payload: TargetsRequest) -> dict[str, Any]:
    engine = get_engine()
    return await asyncio.to_thread(
        engine.set_targets, {m: t.model_dump() for m, t in payload.targets.items()}, payload.goals
    )


@router.post("/live/inject")
async def live_inject(payload: InjectRequest) -> dict[str, Any]:
    if payload.kind not in INCIDENTS or payload.region not in REGIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown incident kind or region.")
    return await asyncio.to_thread(get_engine().inject, payload.kind, payload.region, payload.days)


@router.post("/live/whatif")
async def live_whatif(payload: WhatIfRequest) -> dict[str, Any]:
    try:
        fact = await asyncio.to_thread(get_engine().whatif, payload.category, payload.price_change_pct)
    except NotComputable as exc:
        # The what-if refuses rather than guesses when the evidence is weak.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return fact.to_dict()


@router.post("/live/check")
async def live_check(payload: CheckRequest) -> dict[str, Any]:
    """Run the grounding gate on text you wrote, against the current facts."""
    report = await asyncio.to_thread(get_engine().check_text, payload.text)
    return {"ok": report.ok, "checked": report.checked, "ungrounded": report.ungrounded,
            "misattributed": report.misattributed, "uncited": report.uncited}
