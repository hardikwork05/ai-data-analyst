"""Dataset upload, profiling, and question answering."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.services.ai.query_plan import PlanError, execute_plan, plan_from_question
from app.services.profiling.profiler import profile_dataframe
from app.services.storage import datasets

router = APIRouter(prefix="/datasets")


class DatasetSummary(BaseModel):
    id: str
    filename: str
    row_count: int
    column_count: int
    uploaded_at: str


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class AskResponse(BaseModel):
    question: str
    answer: str
    #: Exactly what was computed, so the user can check the arithmetic.
    method: str
    rows: list[dict[str, Any]]
    scalar: float | None
    chart: dict[str, Any] | None


def _summary(dataset: datasets.Dataset) -> DatasetSummary:
    return DatasetSummary(
        id=dataset.id,
        filename=dataset.filename,
        row_count=int(len(dataset.frame)),
        column_count=int(len(dataset.frame.columns)),
        uploaded_at=dataset.uploaded_at.isoformat(),
    )


@router.post("", response_model=DatasetSummary, status_code=status.HTTP_201_CREATED)
async def upload_dataset(file: UploadFile = File(...)) -> DatasetSummary:
    if not (file.filename or "").lower().endswith((".csv", ".tsv", ".txt")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upload a .csv file.")
    try:
        dataset = datasets.load_csv(await file.read(), file.filename or "upload.csv")
    except datasets.DatasetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _summary(dataset)


@router.get("", response_model=list[DatasetSummary])
async def list_datasets() -> list[DatasetSummary]:
    return [_summary(d) for d in datasets.list_all()]


@router.get("/{dataset_id}/profile")
async def get_profile(dataset_id: str) -> dict[str, Any]:
    try:
        dataset = datasets.get(dataset_id)
    except datasets.DatasetError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return profile_dataframe(dataset.frame).to_dict()


@router.post("/{dataset_id}/ask", response_model=AskResponse)
async def ask(dataset_id: str, payload: AskRequest) -> AskResponse:
    try:
        dataset = datasets.get(dataset_id)
    except datasets.DatasetError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    try:
        plan = plan_from_question(
            payload.question, list(dataset.frame.columns), dataset.kinds
        )
        result = execute_plan(plan, dataset.frame)
    except PlanError as exc:
        # A question this system cannot answer is a 422 with the reason, never a
        # guess. Guessing is the failure mode this whole design exists to avoid.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    return AskResponse(
        question=payload.question,
        answer=result.answer,
        method=result.method,
        rows=result.rows,
        scalar=result.scalar,
        chart=result.chart,
    )
