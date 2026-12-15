"""Mapping a company's real columns onto the names the analyses expect.

Her company's export will not call things `order_date` and `region`. `ColumnMap`
says which of *their* columns means which concept; `prepare` renames, cleans, and
reports what is missing. An analysis whose columns are absent raises
`NotComputable` — the brief then says so instead of inventing an answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .facts import NotComputable

CANONICAL = (
    "order_date", "revenue", "cost", "quantity", "unit_price", "unit_cost",
    "discount_pct", "region", "category", "product", "customer_id", "order_id",
    "returned", "delivery_days",
)


@dataclass
class ColumnMap:
    """canonical name -> the column's real name in the uploaded file."""

    mapping: dict[str, str] = field(default_factory=dict)


@dataclass
class Prepared:
    frame: pd.DataFrame
    #: Canonical columns present after cleaning and derivation.
    available: set[str]
    #: Rows removed, with the reason — reported, never silent.
    dropped: dict[str, int]

    def need(self, *columns: str) -> None:
        missing = [c for c in columns if c not in self.available]
        if missing:
            raise NotComputable("missing column(s): " + ", ".join(missing))


_TRUTHY = {"1", "true", "yes", "y", "returned", "t"}


def _to_flag(series: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.astype(int)
    if pd.api.types.is_numeric_dtype(series):
        return (series.fillna(0) > 0).astype(int)
    return series.astype(str).str.strip().str.lower().isin(_TRUTHY).astype(int)


def prepare(df: pd.DataFrame, colmap: ColumnMap | None = None) -> Prepared:
    mapping = (colmap.mapping if colmap else {})
    rename = {actual: canon for canon, actual in mapping.items() if actual in df.columns}
    frame = df.rename(columns=rename).copy()
    # Only canonical names that exist after renaming are usable.
    frame = frame[[c for c in frame.columns if c in CANONICAL]]
    dropped: dict[str, int] = {}

    if "order_date" not in frame:
        raise NotComputable("an order date column is required (map it to 'order_date')")
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce", format="mixed")
    bad = int(frame["order_date"].isna().sum())
    if bad:
        dropped["unparseable order_date"] = bad
        frame = frame.dropna(subset=["order_date"])

    # Derive what can be derived, in order of how directly it is stated.
    if "revenue" not in frame and {"quantity", "unit_price"} <= set(frame):
        disc = frame["discount_pct"].fillna(0) if "discount_pct" in frame else 0
        frame["revenue"] = frame["quantity"] * frame["unit_price"] * (1 - disc / 100)
    if "cost" not in frame and {"quantity", "unit_cost"} <= set(frame):
        frame["cost"] = frame["quantity"] * frame["unit_cost"]
    if "returned" in frame:
        frame["returned"] = _to_flag(frame["returned"])
    if "revenue" not in frame:
        raise NotComputable("revenue is required, or quantity and unit_price to derive it")

    if "cost" in frame:
        frame["profit"] = frame["revenue"] - frame["cost"]

    if frame.empty:
        raise NotComputable("no usable rows after cleaning")
    available = set(frame.columns)
    return Prepared(frame=frame.reset_index(drop=True), available=available, dropped=dropped)
