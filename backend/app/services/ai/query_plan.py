"""Turning a question into an executable plan.

The rule this module exists to enforce: **a number shown to the user is always
computed by pandas, never written by a language model.**

A model — or, with no API key, the keyword planner below — chooses *which*
operation to run. That choice is expressed as a `QueryPlan`, validated against
the real columns of the dataset, and then executed. If the plan does not
validate it is rejected with a reason. The model never sees the opportunity to
state a statistic, because by the time prose is written the numbers already
exist.

This is the difference between an assistant that is sometimes wrong in a way you
cannot detect, and one whose arithmetic you can re-run yourself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

import pandas as pd

Aggregation = Literal["sum", "mean", "median", "min", "max", "count", "nunique"]

AGGREGATION_WORDS: dict[str, Aggregation] = {
    "total": "sum",
    "sum": "sum",
    # NB: only verbs and quantifiers belong here. A domain noun like "revenue"
    # is a column name; mapping it to an aggregation made "average revenue"
    # resolve to sum, because the noun matched first.
    "average": "mean",
    "avg": "mean",
    "mean": "mean",
    "median": "median",
    "typical": "median",
    "minimum": "min",
    "min": "min",
    "maximum": "max",
    "max": "max",
    "count": "count",
    "how many": "count",
    "number of": "count",
    "distinct": "nunique",
    "unique": "nunique",
}

# Superlatives order a ranking; they do not change what is being measured.
# "lowest revenue by region" means regions ranked by revenue, smallest first —
# not the minimum revenue within each region. Treating them as aggregations
# made the same phrase mean two different things depending on word order.
ASCENDING_WORDS = ("lowest", "smallest", "worst", "bottom", "least", "cheapest", "ascending")
DESCENDING_WORDS = ("highest", "largest", "biggest", "top", "best", "most", "descending")


class PlanError(ValueError):
    """The question could not be turned into something executable."""


@dataclass
class QueryPlan:
    """A single, checkable analytical operation."""

    aggregation: Aggregation
    #: Column being aggregated. None means "count rows".
    metric: str | None = None
    group_by: str | None = None
    sort_desc: bool = True
    limit: int = 10
    filters: list[tuple[str, str, Any]] = field(default_factory=list)

    def describe(self) -> str:
        """Plain English for exactly what was computed, shown beside the result."""
        what = "row count" if self.metric is None else f"{self.aggregation} of {self.metric}"
        text = f"Computed the {what}"
        if self.group_by:
            text += f" for each {self.group_by}"
        if self.filters:
            clauses = ", ".join(f"{c} {op} {v}" for c, op, v in self.filters)
            text += f", filtered to {clauses}"
        if self.group_by:
            text += f", sorted {'high to low' if self.sort_desc else 'low to high'}"
            text += f", top {self.limit}"
        return text + "."


def _match_column(token: str, columns: list[str]) -> str | None:
    """Resolve a word from the question to a real column name."""
    token = token.strip().lower()
    if not token:
        return None
    lowered = {c.lower(): c for c in columns}

    if token in lowered:
        return lowered[token]

    normalised = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in columns}
    key = re.sub(r"[^a-z0-9]", "", token)
    if key in normalised:
        return normalised[key]

    # Longest containment wins, so "unit price" beats "price" when both exist.
    hits = [c for c in columns if key and key in re.sub(r"[^a-z0-9]", "", c.lower())]
    return max(hits, key=len) if hits else None


def plan_from_question(
    question: str,
    columns: list[str],
    kinds: dict[str, str],
) -> QueryPlan:
    """Build a plan from a question, using only the dataset's real columns.

    Deliberately keyword-driven so the whole product works with no API key and
    no per-question cost. An LLM planner can replace this function entirely: it
    would return the same `QueryPlan`, and the validation below still applies.
    """
    q = question.lower().strip()
    if not q:
        raise PlanError("Ask a question about the data.")

    numeric = [c for c in columns if kinds.get(c) == "numeric"]
    groupable = [c for c in columns if kinds.get(c) in ("categorical", "boolean")]

    aggregation: Aggregation | None = None
    for word, agg in AGGREGATION_WORDS.items():
        if re.search(rf"\b{re.escape(word)}\b", q):
            aggregation = agg
            break

    # "by <column>" / "per <column>" / "for each <column>" is the grouping.
    group_by = None
    group_match = re.search(r"\b(?:by|per|for each|across)\s+([a-z0-9_ ]{2,30})", q)
    if group_match:
        group_by = _match_column(group_match.group(1), columns)
    if group_by is None:
        for candidate in groupable:
            if re.search(rf"\b{re.escape(candidate.lower())}\b", q):
                group_by = candidate
                break

    # The metric is a numeric column named in the question.
    metric = None
    for candidate in numeric:
        if re.search(rf"\b{re.escape(candidate.lower())}\b", q):
            metric = candidate
            break
    if metric is None and aggregation not in ("count", "nunique"):
        metric = numeric[0] if numeric else None

    if aggregation is None:
        aggregation = "count" if metric is None else "sum"
    if aggregation in ("count",):
        metric = None

    sort_desc = not re.search(r"\b(lowest|smallest|worst|bottom|least|ascending)\b", q)

    limit_match = re.search(r"\b(?:top|bottom|first)\s+(\d{1,3})\b", q)
    limit = int(limit_match.group(1)) if limit_match else 10

    plan = QueryPlan(
        aggregation=aggregation,
        metric=metric,
        group_by=group_by,
        sort_desc=sort_desc,
        limit=max(1, min(limit, 100)),
    )
    validate_plan(plan, columns, kinds)
    return plan


def validate_plan(plan: QueryPlan, columns: list[str], kinds: dict[str, str]) -> None:
    """Reject a plan that cannot be executed, with a reason a user can act on.

    This is the gate an LLM-produced plan passes through too. A model that
    hallucinates a column name fails here rather than downstream.
    """
    if plan.metric is not None:
        if plan.metric not in columns:
            raise PlanError(f'There is no column called "{plan.metric}" in this dataset.')
        if plan.aggregation in ("sum", "mean", "median", "std") and kinds.get(plan.metric) != "numeric":
            raise PlanError(
                f'"{plan.metric}" is not numeric, so it cannot be averaged or totalled.'
            )
    elif plan.aggregation not in ("count", "nunique"):
        raise PlanError("No numeric column was found to measure.")

    if plan.group_by is not None and plan.group_by not in columns:
        raise PlanError(f'There is no column called "{plan.group_by}" to group by.')

    for column, _op, _value in plan.filters:
        if column not in columns:
            raise PlanError(f'Cannot filter on "{column}": no such column.')


@dataclass
class QueryResult:
    plan: QueryPlan
    #: Rows actually computed, ready to render as a table or a chart.
    rows: list[dict[str, Any]]
    #: The single figure, when the question has one answer rather than a series.
    scalar: float | None
    #: A sentence containing only computed values.
    answer: str
    #: What was run, so the user can check it.
    method: str
    chart: dict[str, Any] | None


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    return value


def execute_plan(plan: QueryPlan, df: pd.DataFrame) -> QueryResult:
    """Run the plan with pandas and build a sentence from the result."""
    frame = df

    for column, op, value in plan.filters:
        series = frame[column]
        if op == "==":
            frame = frame[series == value]
        elif op == ">":
            frame = frame[series > value]
        elif op == "<":
            frame = frame[series < value]
        else:
            raise PlanError(f"Unsupported filter operator: {op}")

    if frame.empty:
        return QueryResult(
            plan=plan,
            rows=[],
            scalar=None,
            answer="No rows match that question.",
            method=plan.describe(),
            chart=None,
        )

    label = "count" if plan.metric is None else f"{plan.aggregation}_{plan.metric}"

    if plan.group_by:
        grouped = frame.groupby(plan.group_by, dropna=True)
        series = (
            grouped.size()
            if plan.metric is None
            else grouped[plan.metric].agg(plan.aggregation)
        )
        series = series.sort_values(ascending=not plan.sort_desc).head(plan.limit)

        rows = [
            {plan.group_by: _round(index), label: _round(value)}
            for index, value in series.items()
        ]
        top_name, top_value = rows[0][plan.group_by], rows[0][label]
        measure = label.replace("_", " ")
        # "leads" is only true of a descending ranking. Ascending means lowest.
        verb = "has the highest" if plan.sort_desc else "has the lowest"
        if isinstance(top_value, (int, float)):
            answer = f"{top_name} {verb} {measure} at {top_value:,}"
            if len(rows) > 1:
                runner = "then" if plan.sort_desc else "then"
                answer += f", {runner} {rows[1][plan.group_by]} at {rows[1][label]:,}."
            else:
                answer += "."
        else:
            answer = f"{top_name} {verb} {measure}."

        chart = {
            "type": "bar",
            "x": [r[plan.group_by] for r in rows],
            "y": [r[label] for r in rows],
            "x_label": plan.group_by,
            "y_label": label.replace("_", " "),
        }
        return QueryResult(plan, rows, None, answer, plan.describe(), chart)

    # No grouping: a single figure.
    if plan.metric is None:
        value = float(len(frame))
    else:
        value = float(getattr(frame[plan.metric], plan.aggregation)())

    value = round(value, 4)
    subject = "rows" if plan.metric is None else f"{plan.aggregation} of {plan.metric}"
    return QueryResult(
        plan=plan,
        rows=[{label: value}],
        scalar=value,
        answer=f"The {subject} is {value:,}.",
        method=plan.describe(),
        chart=None,
    )
