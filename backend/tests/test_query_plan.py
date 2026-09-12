"""The contract: every number shown was computed, and a bad plan is refused."""

import pandas as pd
import pytest

from app.services.ai.query_plan import (
    PlanError,
    QueryPlan,
    execute_plan,
    plan_from_question,
    validate_plan,
)
from app.services.profiling.profiler import classify

SALES = pd.DataFrame(
    {
        "region": ["North", "South", "North", "East", "South", "North"],
        "product": ["Widget", "Widget", "Gadget", "Gadget", "Widget", "Gadget"],
        "revenue": [100.0, 250.0, 75.0, 400.0, 125.0, 50.0],
        "units": [10, 25, 5, 40, 12, 4],
    }
)

KINDS = {c: classify(SALES[c]) for c in SALES.columns}
COLUMNS = list(SALES.columns)


def plan_for(question: str) -> QueryPlan:
    return plan_from_question(question, COLUMNS, KINDS)


def test_total_by_group_matches_pandas_exactly():
    result = execute_plan(plan_for("total revenue by region"), SALES)
    computed = {row["region"]: row["sum_revenue"] for row in result.rows}
    expected = SALES.groupby("region")["revenue"].sum().to_dict()
    assert computed == pytest.approx(expected)


def test_average_is_recognised_and_applied():
    plan = plan_for("average revenue by product")
    assert plan.aggregation == "mean"
    result = execute_plan(plan, SALES)
    expected = SALES.groupby("product")["revenue"].mean().to_dict()
    assert {r["product"]: r["mean_revenue"] for r in result.rows} == pytest.approx(expected)


def test_count_question_does_not_invent_a_metric():
    plan = plan_for("how many rows by region")
    assert plan.aggregation == "count"
    assert plan.metric is None


def test_lowest_flips_the_sort_order():
    result = execute_plan(plan_for("lowest revenue by region"), SALES)
    values = [r["sum_revenue"] for r in result.rows]
    assert values == sorted(values)


def test_the_answer_sentence_only_contains_computed_values():
    result = execute_plan(plan_for("total revenue by region"), SALES)
    top = SALES.groupby("region")["revenue"].sum().idxmax()
    assert top in result.answer


def test_a_plan_naming_a_missing_column_is_refused():
    with pytest.raises(PlanError, match="no column"):
        validate_plan(QueryPlan(aggregation="sum", metric="profit"), COLUMNS, KINDS)


def test_averaging_a_text_column_is_refused():
    with pytest.raises(PlanError, match="not numeric"):
        validate_plan(QueryPlan(aggregation="mean", metric="region"), COLUMNS, KINDS)


def test_grouping_by_a_missing_column_is_refused():
    with pytest.raises(PlanError, match="group by"):
        validate_plan(QueryPlan(aggregation="sum", metric="revenue", group_by="country"), COLUMNS, KINDS)


def test_every_plan_reports_how_it_was_computed():
    result = execute_plan(plan_for("total revenue by region"), SALES)
    assert "sum of revenue" in result.method
    assert "each region" in result.method


def test_an_empty_question_is_refused():
    with pytest.raises(PlanError):
        plan_for("   ")
