"""AI COO / CSO copilot endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.services.copilot import synthetic
from app.services.copilot.brief import OllamaClient, build_brief
from app.services.copilot.company import DEMO_COMPANY, CompanyProfile
from app.services.copilot.facts import NotComputable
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
