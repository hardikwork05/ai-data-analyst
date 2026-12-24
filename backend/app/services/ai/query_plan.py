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


RANKING_WORDS = frozenset(ASCENDING_WORDS + DESCENDING_WORDS)
GROUPING_WORDS = frozenset({"by", "per", "each", "across"})
ROW_WORDS = frozenset({"row", "record", "entry", "entries", "line"})

# Words that shape a sentence without changing what it asks for. Anything that
# is not here, not a column and not an operation makes the question refusable.
FILLER_WORDS = frozenset(
    """a all an and any are as at be can chart compare calculate compute could data
    dataset did display do does file find for from get give graph had has have how
    i in is it its list many me much my number of on our overall please plot rank
    ranked report s see show sort sorted split table tell that the their there
    these this to us value values was we were what which who whose will with would
    you your""".split()
)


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
        if self.metric is None:
            what = "row count"
        elif self.aggregation == "nunique":
            what = f"number of distinct {self.metric} values"
        else:
            what = f"{self.aggregation} of {self.metric}"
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


def _words(text: str) -> list[str]:
    """Lower-case words, splitting on punctuation and underscores."""
    return re.findall(r"[^\W_]+", text.lower())


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _find_columns(
    words: list[str], columns: list[str], kinds: dict[str, str], reserved: set[int]
) -> dict[int, tuple[str, int]]:
    """Columns named in the question: {position: (column, words used)}."""
    stems = [_singular(w) for w in words]
    parts = {c: [_singular(w) for w in _words(c)] for c in columns}
    found: dict[int, tuple[str, int]] = {}
    taken = set(reserved)

    # Whole names first, longest first, so "unit price" beats "price".
    for column in sorted(columns, key=lambda c: -len(parts[c])):
        size = len(parts[column])
        for i in range(len(words) - size + 1) if size else ():
            span = set(range(i, i + size))
            if stems[i : i + size] == parts[column] and not span & taken:
                found[i] = (column, size)
                taken |= span
                break

    # Then a single word of a longer name: "discount" for "discount_pct".
    for i, word in enumerate(words):
        if i in taken or word in FILLER_WORDS or len(word) < 3:
            continue
        hits = [c for c in columns if stems[i] in parts[c]]
        # "orders" means order_id rather than order_date.
        hits = [c for c in hits if kinds.get(c) != "datetime"] or hits
        if len(hits) > 1:
            raise PlanError(f'"{word}" could be {" or ".join(hits)}. Use the full column name.')
        if hits:
            found[i] = (hits[0], 1)
            taken.add(i)
    return found


def _find_aggregation(words: list[str]) -> tuple[Aggregation | None, set[int]]:
    """The calculation asked for, and the positions of the words that said so."""
    hits: dict[int, Aggregation] = {}
    for phrase, aggregation in AGGREGATION_WORDS.items():
        target = phrase.split()
        for i in range(len(words) - len(target) + 1):
            if words[i : i + len(target)] == target:
                hits.update({i + k: aggregation for k in range(len(target))})
    kinds_found = set(hits.values())
    if "nunique" in kinds_found:  # "how many unique regions"
        return "nunique", set(hits)
    if "count" in kinds_found:  # "total number of rows"
        return "count", set(hits)
    if len(kinds_found) > 1:
        raise PlanError("Ask for one calculation at a time.")
    return (kinds_found.pop() if kinds_found else None), set(hits)


def plan_from_question(
    question: str,
    columns: list[str],
    kinds: dict[str, str],
) -> QueryPlan:
    """Build a plan from a question, using only the dataset's real columns.

    Deliberately keyword-driven so the whole product works with no API key and
    no per-question cost. An LLM planner can replace this function entirely: it
    would return the same `QueryPlan`, and the validation below still applies.

    Two rules keep it from answering a question nobody asked. Every word has to
    be understood, and every column named has to be used. If either fails the
    question is refused with the reason, because an answer that quietly dropped
    "in the south" looks exactly like a correct one.
    """
    words = _words(question)
    if not words:
        raise PlanError("Ask a question about the data.")

    numeric = [c for c in columns if kinds.get(c) == "numeric"]

    aggregation, used = _find_aggregation_or_column(words, columns)
    named = _find_columns(words, columns, kinds, used)
    for i, (_column, size) in named.items():
        used |= set(range(i, i + size))

    limit = 10
    ranked = any(w in RANKING_WORDS for i, w in enumerate(words) if i not in used)
    for i, word in enumerate(words):
        if word.isdigit() and i and words[i - 1] in ("top", "bottom", "first"):
            limit = int(word)
            ranked = True
            used |= {i - 1, i}

    # "by <column>" is the grouping, and it has to name a real one.
    group_at = None
    for i, word in enumerate(words):
        if word not in GROUPING_WORDS or i in used:
            continue
        nxt = next((j for j in range(i + 1, len(words)) if j in used or words[j] not in FILLER_WORDS | GROUPING_WORDS), None)
        if nxt is not None and nxt in named:
            group_at = nxt
            break
        if nxt is not None and nxt not in used:
            raise PlanError(
                f'There is no column called "{words[nxt]}" to group by. {_columns_hint(columns)}'
            )

    for i, word in enumerate(words):
        known = FILLER_WORDS | GROUPING_WORDS | RANKING_WORDS
        if i in used or word in known or _singular(word) in ROW_WORDS or word in ROW_WORDS:
            continue
        raise PlanError(
            f'"{word}" is not a column in this file, and questions cannot filter on a value yet. '
            f"{_columns_hint(columns)}"
        )

    order = [named[i][0] for i in sorted(named)]
    group_by = named[group_at][0] if group_at is not None else None
    rest = [c for c in order if c != group_by]
    counting = aggregation in ("count", "nunique")

    if group_by in numeric and not counting and rest and not any(c in numeric for c in rest):
        # "top products by revenue" ranks products; it does not group by revenue.
        group_by, rest = rest[0], [group_by, *rest[1:]]
    if group_by is None and not counting:
        group_by = next((c for c in rest if kinds.get(c) in ("categorical", "boolean")), None)
        rest = [c for c in rest if c != group_by]

    if len(rest) > 1:
        raise PlanError(f"Ask about one column at a time. This names {' and '.join(rest)}.")
    metric = rest[0] if rest else None

    if metric is not None and metric not in numeric and aggregation in (None, "count"):
        aggregation = "nunique"  # "how many products", "which region has the most orders"
    elif metric in numeric and aggregation == "count":
        raise PlanError(f'Did you mean "total {metric}", or how many rows there are?')
    elif metric is None and aggregation == "nunique":
        raise PlanError(f"Say which column to count distinct values of. {_columns_hint(columns)}")
    elif metric is None and aggregation is None and any(_singular(w) in ROW_WORDS or w in ROW_WORDS for w in words):
        aggregation = "count"
    elif metric is None and aggregation != "count":
        if len(numeric) != 1:
            choices = ", ".join(numeric) if numeric else "none"
            raise PlanError(f"Say which number to use. Numeric columns here: {choices}.")
        metric = numeric[0]

    sort_desc = not any(w in ASCENDING_WORDS for w in words)
    if ranked and group_by is None:
        if limit != 10 or {"who", "which", "whose"} & set(words) or counting:
            raise PlanError('Say what to rank, for example "highest revenue by region".')
        aggregation = aggregation or ("max" if sort_desc else "min")

    plan = QueryPlan(
        aggregation=aggregation or "sum",
        metric=metric,
        group_by=group_by,
        sort_desc=sort_desc,
        limit=max(1, min(limit, 100)),
    )
    validate_plan(plan, columns, kinds)
    return plan


def _find_aggregation_or_column(
    words: list[str], columns: list[str]
) -> tuple[Aggregation | None, set[int]]:
    """Like `_find_aggregation`, for files with a column called "total" or "count".

    "average total by region" asks for the mean of that column, and "total by
    region" for its sum. "total revenue" is still a sum of revenue.
    """
    singles = {_words(c)[0] for c in columns if len(_words(c)) == 1}
    for i, word in enumerate(words):
        if word not in singles or word not in AGGREGATION_WORDS:
            continue
        others = [w for j, w in enumerate(words) if j != i and w in singles - GROUPING_WORDS]
        after_by = {words[j + 1] for j in range(len(words) - 1) if words[j] in GROUPING_WORDS}
        if all(w in after_by for w in others):
            masked = words[:i] + [""] + words[i + 1 :]
            return _find_aggregation(masked)
    return _find_aggregation(words)


def _columns_hint(columns: list[str]) -> str:
    shown = ", ".join(columns[:12]) + (", and more" if len(columns) > 12 else "")
    return f"Columns here: {shown}."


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
        measure = f"distinct {plan.metric} count" if plan.aggregation == "nunique" else label.replace("_", " ")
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
    if plan.metric is None:
        subject = "row count"
    elif plan.aggregation == "nunique":
        subject = f"number of distinct {plan.metric} values"
    else:
        subject = f"{plan.aggregation} of {plan.metric}"
    return QueryResult(
        plan=plan,
        rows=[{label: value}],
        scalar=value,
        answer=f"The {subject} is {value:,g}." if value.is_integer() and abs(value) < 1e6 else f"The {subject} is {value:,}.",
        method=plan.describe(),
        chart=None,
    )
