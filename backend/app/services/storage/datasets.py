"""In-process dataset store.

Datasets live in memory for the life of the process, keyed by id. That is a
deliberate limit, not an oversight: the analysis path is the interesting part of
this codebase, and a Postgres round trip per question would add latency and
setup cost without changing any answer.

Swapping this for object storage plus a metadata table means reimplementing
`put` / `get` / `list`; nothing above this module reaches into the dict.
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd

#: Refuse anything large enough to make an in-memory store a bad idea.
MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 500_000


class DatasetError(ValueError):
    """The upload could not be read as a dataset."""


@dataclass
class Dataset:
    id: str
    filename: str
    frame: pd.DataFrame
    uploaded_at: datetime

    @property
    def kinds(self) -> dict[str, str]:
        from app.services.profiling.profiler import classify

        return {col: classify(self.frame[col]) for col in self.frame.columns}


_STORE: dict[str, Dataset] = {}


def load_csv(raw: bytes, filename: str) -> Dataset:
    if len(raw) > MAX_BYTES:
        raise DatasetError(f"File is larger than {MAX_BYTES // (1024 * 1024)}MB.")
    if not raw.strip():
        raise DatasetError("The file is empty.")

    try:
        frame = pd.read_csv(io.BytesIO(raw))
    except UnicodeDecodeError:
        # Spreadsheets exported on Windows are frequently cp1252, not UTF-8.
        try:
            frame = pd.read_csv(io.BytesIO(raw), encoding="latin-1")
        except Exception as exc:  # noqa: BLE001 - surfaced to the user as-is
            raise DatasetError(f"Could not read the file: {exc}") from exc
    except pd.errors.EmptyDataError as exc:
        raise DatasetError("The file has no columns.") from exc
    except Exception as exc:  # noqa: BLE001
        raise DatasetError(f"Could not parse the CSV: {exc}") from exc

    if frame.empty:
        raise DatasetError("The file parsed, but has no rows.")
    if len(frame) > MAX_ROWS:
        raise DatasetError(f"File has more than {MAX_ROWS:,} rows.")

    # Trailing spaces in headers are invisible and break every later lookup.
    frame.columns = [str(c).strip() for c in frame.columns]

    dataset = Dataset(
        id=uuid.uuid4().hex[:12],
        filename=filename,
        frame=frame,
        uploaded_at=datetime.now(timezone.utc),
    )
    _STORE[dataset.id] = dataset
    return dataset


def put_frame(frame: pd.DataFrame, filename: str) -> Dataset:
    """Register a dataframe that did not arrive as a CSV upload (e.g. the demo)."""
    dataset = Dataset(
        id=uuid.uuid4().hex[:12],
        filename=filename,
        frame=frame,
        uploaded_at=datetime.now(timezone.utc),
    )
    _STORE[dataset.id] = dataset
    return dataset


def get(dataset_id: str) -> Dataset:
    dataset = _STORE.get(dataset_id)
    if dataset is None:
        raise DatasetError("That dataset is not loaded. Upload it again.")
    return dataset


def list_all() -> list[Dataset]:
    return sorted(_STORE.values(), key=lambda d: d.uploaded_at, reverse=True)


def clear() -> None:
    _STORE.clear()
