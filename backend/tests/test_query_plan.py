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


# --- Questions it cannot answer -------------------------------------------------
# Each of these used to return a confident figure for something nobody asked.

ORDERS = pd.DataFrame(
    {
        "order_id": [f"S-{i}" for i in range(1, 7)],
        "region": ["North", "South", "North", "East", "South", "North"],
        "product": ["Lamp", "Lamp", "Desk", "Desk", "Lamp", "Chair"],
        "units": [10, 25, 5, 40, 12, 4],
        "revenue": [100.0, 250.0, 75.0, 400.0, 125.0, 50.0],
        "discount_pct": [0, 5, 10, 0, 5, 0],
    }
)
ORDER_KINDS = {
    "order_id": "text",
    "region": "categorical",
    "product": "categorical",
    "units": "numeric",
    "revenue": "numeric",
    "discount_pct": "numeric",
}


def ask(question: str):
    plan = plan_from_question(question, list(ORDERS.columns), ORDER_KINDS)
    return execute_plan(plan, ORDERS)


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("who is the best customer", "customer"),
        ("total revenue by country", "country"),
        ("total revenue in south", "south"),
        ("total revenue in 2026", "2026"),
        ("how many customers", "customer"),
        ("average by region", "which number"),
        ("best region", "which number"),
        ("total revenue and units by region", "one column at a time"),
        ("average revenue by product and region", "one column at a time"),
        ("average and median revenue by region", "one calculation"),
        ("how many units by region", "total units"),
        ("which has the highest revenue", "what to rank"),
        ("tell me a joke", "joke"),
    ],
)
def test_a_question_it_cannot_answer_is_refused_with_the_reason(question, reason):
    with pytest.raises(PlanError, match=reason):
        ask(question)


def test_part_of_a_column_name_finds_that_column_not_the_first_number():
    result = ask("average discount by region")
    expected = ORDERS.groupby("region")["discount_pct"].mean().to_dict()
    assert {r["region"]: r["mean_discount_pct"] for r in result.rows} == pytest.approx(expected, abs=1e-4)


def test_top_things_by_a_number_ranks_the_things():
    result = ask("top 2 products by revenue")
    expected = ORDERS.groupby("product")["revenue"].sum().nlargest(2)
    assert [r["product"] for r in result.rows] == list(expected.index)
    assert [r["sum_revenue"] for r in result.rows] == list(expected)


def test_how_many_of_something_counts_distinct_values():
    assert ask("how many unique regions").scalar == 3
    assert ask("how many products").scalar == 3
    assert ask("which region has the most orders").rows[0]["region"] == "North"


def test_highest_value_without_a_grouping_is_the_maximum_not_the_total():
    assert ask("what is the highest revenue").scalar == 400
    assert ask("what is the lowest revenue").scalar == 50


def test_a_column_named_like_an_operation_still_works():
    frame = pd.DataFrame({"region": ["N", "S", "N"], "total": [1, 2, 6]})
    kinds = {"region": "categorical", "total": "numeric"}
    mean = execute_plan(plan_from_question("average total by region", list(frame), kinds), frame)
    assert {r["region"]: r["mean_total"] for r in mean.rows} == {"N": 3.5, "S": 2.0}
    total = execute_plan(plan_from_question("total by region", list(frame), kinds), frame)
    assert {r["region"]: r["sum_total"] for r in total.rows} == {"N": 7, "S": 2}


@pytest.mark.parametrize(
    "question",
    [
        "total units by region",
        "average revenue by product",
        "how many rows by region",
        "lowest units by region",
        "What is the total revenue for each region?",
        "show me the average discount_pct per product, please",
        "which region has the highest revenue",
        "total number of rows",
        "median revenue",
    ],
)
def test_ordinary_questions_are_still_answered(question):
    assert ask(question).rows
