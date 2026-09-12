"""Column classification decides which questions are askable, so it is pinned."""

import pandas as pd

from app.services.profiling.profiler import classify, profile_dataframe


def test_iso_date_strings_are_recognised_as_dates():
    # pandas 3.0 gives string columns a dedicated `str` dtype. A check written
    # as `dtype == object` silently stopped matching, and every date column was
    # classified as categorical.
    dates = pd.Series(["2025-03-14", "2025-07-02", "2025-01-09", "2025-11-30"])
    assert classify(dates) == "datetime"


def test_numeric_boolean_and_label_columns_are_distinguished():
    assert classify(pd.Series([1.5, 2.5, 3.5])) == "numeric"
    assert classify(pd.Series([True, False, True])) == "boolean"
    assert classify(pd.Series(["North", "South", "North", "East"])) == "categorical"


def test_high_cardinality_strings_are_text_not_labels():
    ids = pd.Series([f"free form note number {i}" for i in range(200)])
    assert classify(ids) == "text"


def test_profile_reports_nulls_and_ranges_from_the_data():
    df = pd.DataFrame({"amount": [10.0, None, 30.0, 40.0]})
    profile = profile_dataframe(df)
    column = profile.columns[0]
    assert column.null_count == 1
    assert column.null_pct == 25.0
    assert column.min == 10.0
    assert column.max == 40.0


def test_duplicate_rows_are_warned_about():
    df = pd.DataFrame({"a": [1, 1, 2], "b": ["x", "x", "y"]})
    assert any("duplicate" in w.lower() for w in profile_dataframe(df).warnings)


def test_a_constant_column_is_called_out_as_uninformative():
    df = pd.DataFrame({"currency": ["INR"] * 20, "amount": range(20)})
    assert any("single value" in w for w in profile_dataframe(df).warnings)
