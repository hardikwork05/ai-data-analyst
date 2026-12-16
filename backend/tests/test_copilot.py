"""Tests for the AI COO/CSO copilot.

Most assertions are against the synthetic company, whose problems are planted on
known dates — so "did it find the problem?" has a checkable answer.
"""

from __future__ import annotations

import warnings

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.services.copilot import coo, cso
from app.services.copilot.brief import build_brief
from app.services.copilot.company import DEMO_COMPANY, CompanyProfile
from app.services.copilot.facts import Fact, NotComputable
from app.services.copilot.grounding import extract_numbers, verify
from app.services.copilot.schema import ColumnMap, prepare
from app.services.copilot.synthetic import CATEGORIES, PLANTED, generate

warnings.filterwarnings("ignore")


@pytest.fixture(scope="module")
def data():
    frame, _ = generate()
    return frame


@pytest.fixture(scope="module")
def prepared(data):
    return prepare(data)


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #

def test_prepare_maps_foreign_column_names(data):
    renamed = data.rename(columns={"order_date": "Date of Sale", "region": "Zone"})
    p = prepare(renamed, ColumnMap({"order_date": "Date of Sale", "region": "Zone"}))
    assert {"order_date", "region"} <= p.available


def test_prepare_requires_a_date_and_revenue(data):
    with pytest.raises(NotComputable):
        prepare(data.drop(columns=["order_date"]))
    with pytest.raises(NotComputable):
        prepare(data.drop(columns=["revenue", "unit_price"]))


def test_prepare_reports_dropped_rows_instead_of_hiding_them(data):
    dirty = data.copy()
    dirty["order_date"] = dirty["order_date"].astype(str)
    dirty.loc[:4, "order_date"] = "not a date"
    p = prepare(dirty)
    assert p.dropped["unparseable order_date"] == 5


def test_prepare_derives_revenue_and_profit():
    df = pd.DataFrame({"order_date": ["2025-01-01"] * 3, "quantity": [2, 1, 3], "unit_price": [10.0, 20.0, 5.0],
                       "unit_cost": [6.0, 12.0, 3.0], "discount_pct": [0, 50, 0]})
    p = prepare(df)
    assert p.frame["revenue"].tolist() == [20.0, 10.0, 15.0]
    # 2nd row: 1 x 20 at 50% off = 10 revenue against 12 cost -> a loss, correctly.
    assert p.frame["profit"].tolist() == [8.0, -2.0, 6.0]


# --------------------------------------------------------------------------- #
# COO
# --------------------------------------------------------------------------- #

def test_weekly_series_keeps_the_last_complete_week(prepared):
    """Regression: the final full week was once discarded along with the partial one."""
    weekly = coo._weekly(prepared.frame, "revenue", "sum", 1)
    assert weekly.index[-1] == pd.Timestamp("2025-06-29")  # data ends Monday 06-30


def test_kpis_use_percentage_points_for_percentage_metrics(prepared):
    facts = {f.id: f for f in coo.kpi_snapshot(prepared, DEMO_COMPANY)}
    assert "percentage points" in facts["coo.kpi.return_rate_pct"].statement
    assert "percentage points" not in facts["coo.kpi.revenue"].statement


def test_target_breach_is_flagged(prepared):
    facts = {f.id: f for f in coo.kpi_snapshot(prepared, DEMO_COMPANY)}
    assert "below the target of 35.0" in facts["coo.kpi.gross_margin_pct"].statement
    assert facts["coo.kpi.gross_margin_pct"].severity in ("watch", "alert")


def test_recent_scan_finds_exactly_the_planted_recent_problems(prepared):
    found = {(f.evidence["group"], f.evidence["metric"]) for f in coo.detect_anomalies(prepared)}
    assert found == {("West", "return_rate_pct"), ("East", "avg_delivery_days")}


def test_full_history_scan_has_full_recall_of_planted_weeks(prepared):
    facts = coo.detect_anomalies(prepared, recent_weeks=None)
    flagged = {(f.evidence["group"], f.evidence["metric"], f.evidence["week_ending"]) for f in facts}
    planted_weeks = {
        ("West", "return_rate_pct", "2025-06-08"), ("West", "return_rate_pct", "2025-06-15"),
        ("East", "avg_delivery_days", "2025-06-22"), ("East", "avg_delivery_days", "2025-06-29"),
        ("South", "orders", "2025-03-09"), ("South", "orders", "2025-03-16"),
    }
    assert planted_weeks <= flagged


def test_stricter_threshold_trades_recall_for_precision(prepared):
    """The trade-off is real and measured: see evaluation/anomaly_benchmark.py."""
    planted = {
        ("West", "return_rate_pct", "2025-06-08"), ("West", "return_rate_pct", "2025-06-15"),
        ("East", "avg_delivery_days", "2025-06-22"), ("East", "avg_delivery_days", "2025-06-29"),
        ("South", "orders", "2025-03-09"), ("South", "orders", "2025-03-16"),
    }

    def run(z):
        return {(f.evidence["group"], f.evidence["metric"], f.evidence["week_ending"])
                for f in coo.detect_anomalies(prepared, recent_weeks=None, z_threshold=z)}

    loose, strict = run(3.5), run(7.0)
    assert len(strict) <= len(loose)
    assert len(strict & planted) / len(strict) >= len(loose & planted) / len(loose)


def test_planted_catalogue_matches_what_the_tests_expect():
    assert {(i.region, i.metric) for i in PLANTED} == {
        ("West", "return_rate_pct"), ("East", "avg_delivery_days"), ("South", "revenue")}


def test_forecast_reports_its_own_backtest(prepared):
    facts, table = coo.forecast_revenue(prepared)
    ids = {f.id for f in facts}
    assert ids == {"coo.forecast.revenue", "coo.forecast.backtest"}
    assert len(table) == 8 and (table["low"] < table["forecast"]).all() and (table["forecast"] < table["high"]).all()


def test_forecast_refuses_short_history(data):
    short = prepare(data[data["order_date"] < "2024-03-01"])
    with pytest.raises(NotComputable):
        coo.forecast_revenue(short)


# --------------------------------------------------------------------------- #
# CSO
# --------------------------------------------------------------------------- #

def test_rfm_segments_partition_all_customers_and_rank_by_value(prepared):
    facts, table = cso.rfm_segments(prepared)
    assert table["customer_id"].nunique() == sum(f.evidence["customers"] for f in facts)
    share = {f.evidence["segment"]: f.evidence["revenue_share_pct"] for f in facts}
    assert share["Champions"] > share["Loyal"] > share["Occasional"] > share["Lapsed"]
    assert abs(sum(share.values()) - 100) < 0.5


def test_rfm_is_deterministic(prepared):
    a = [f.statement for f in cso.rfm_segments(prepared)[0]]
    b = [f.statement for f in cso.rfm_segments(prepared)[0]]
    assert a == b


def test_abc_classes_add_up(prepared):
    ev = cso.abc_analysis(prepared)[0].evidence
    assert ev["class_a_count"] + ev["class_b_count"] + ev["class_c_count"] == ev["total"]
    assert ev["class_a_revenue_share_pct"] >= 80


def test_matrix_identifies_the_planted_decline_in_home(prepared):
    facts = {f.evidence["item"]: f for f in cso.growth_margin_matrix(prepared)}
    assert facts["Home"].evidence["growth_pct"] < -20
    # A fast-falling cash cow must not be told to harvest the cash.
    assert "harvest the cash" not in facts["Home"].statement
    assert "falling fast" in facts["Home"].statement
    assert facts["Home"].severity == "watch"


def test_matrix_needs_enough_history(data):
    with pytest.raises(NotComputable):
        cso.growth_margin_matrix(prepare(data[data["order_date"] < "2024-06-01"]))


def test_elasticity_confidence_interval_covers_the_planted_truth(prepared):
    est = cso.price_elasticity(prepared, "Electronics")
    truth = CATEGORIES["Electronics"][2]
    assert est["ci_low"] <= truth <= est["ci_high"]
    assert est["elasticity"] < 0


def test_elasticity_refuses_when_effect_is_not_reliable(prepared):
    with pytest.raises(NotComputable, match="no reliable price effect"):
        cso.price_elasticity(prepared, "Grocery")


def test_elasticity_refuses_when_price_never_varies(data):
    flat = prepare(data.assign(discount_pct=0.0))
    with pytest.raises(NotComputable, match="barely varied"):
        cso.price_elasticity(flat, "Electronics")


def test_price_cut_on_thin_margin_category_raises_revenue_but_lowers_profit(prepared):
    fact = cso.simulate_price_change(prepared, "Electronics", -10)
    assert fact.evidence["revenue_change_pct"] > 0
    assert fact.evidence["profit_change_pct"] < 0
    assert fact.evidence["profit_low"] <= fact.evidence["profit_high"]


# --------------------------------------------------------------------------- #
# Grounding
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def facts(data):
    return build_brief(data).facts


def _rr(facts):
    return next(f for f in facts if f.id == "coo.kpi.return_rate_pct")


def test_numbers_extraction_ignores_dates_and_citations():
    nums = [v for v, _ in extract_numbers("On 2025-06-30 [coo.kpi.revenue] revenue was 1,204.5 (+3.0%).")]
    assert nums == [1204.5, 3.0]


def test_faithful_sentence_passes_strict_grounding(facts):
    ev = _rr(facts).evidence
    text = f"Return rate stood at {ev['current']:.1f} against a target of {ev['target']:.1f} [coo.kpi.return_rate_pct]."
    assert verify(text, facts, require_citations=True).ok


def test_invented_figure_is_rejected(facts):
    r = verify("Returns are costing us 84,000 a month [coo.kpi.return_rate_pct].", facts, require_citations=True)
    assert not r.ok and 84000.0 in r.ungrounded


def test_true_figure_attached_to_wrong_claim_is_caught_only_in_strict_mode(facts):
    other = next(f for f in facts if f.id == "coo.kpi.revenue")
    wrong = f"Return rate stood at {other.evidence['current']:.0f} [coo.kpi.return_rate_pct]."
    assert verify(wrong, facts).ok  # loose mode: the number exists somewhere
    strict = verify(wrong, facts, require_citations=True)
    assert not strict.ok and strict.misattributed


def test_uncited_figures_are_rejected_in_strict_mode(facts):
    ev = _rr(facts).evidence
    r = verify(f"Return rate stood at {ev['current']:.1f}.", facts, require_citations=True)
    assert not r.ok and r.uncited


def test_rounding_to_written_precision_is_accepted():
    f = Fact("x", "coo", "k", "info", "Value was 22.77.", {"v": 22.77}, "")
    assert verify("About 22.8 [x].", [f], require_citations=True).ok
    assert not verify("About 23.8 [x].", [f], require_citations=True).ok


# --------------------------------------------------------------------------- #
# Brief
# --------------------------------------------------------------------------- #

def test_brief_without_llm_uses_template_and_lists_nothing_skipped(data):
    b = build_brief(data)
    assert b.summary_source == "template" and not b.skipped
    assert b.facts[0].severity == "alert"  # most severe first


def test_brief_accepts_a_grounded_llm_summary(data):
    def fake_llm(prompt: str) -> str:
        return "Delivery slipped in the East [coo.anomaly.avg_delivery_days.East.2025-06-29]."
    b = build_brief(data, llm=fake_llm)
    assert b.summary_source == "llm" and b.grounding.ok


def test_brief_rejects_an_llm_summary_with_an_invented_number(data):
    def lying_llm(prompt: str) -> str:
        return "We will lose 9,999,999 this quarter [coo.kpi.revenue]."
    b = build_brief(data, llm=lying_llm)
    assert b.summary_source == "template"
    assert 9999999.0 in b.grounding.ungrounded
    assert b.llm_rejected


def test_brief_survives_an_offline_llm(data):
    def broken(prompt: str) -> str:
        raise ConnectionError("ollama not running")
    b = build_brief(data, llm=broken)
    assert b.summary_source == "template" and "unavailable" in b.llm_rejected


def test_brief_says_what_it_could_not_assess_when_columns_are_missing(data):
    slim = data[["order_date", "revenue"]]
    b = build_brief(slim)
    skipped = {name for name, _ in b.skipped}
    assert {"Customer segmentation", "Growth-margin matrix", "Anomaly detection"} <= skipped
    assert any(f.id == "coo.kpi.revenue" for f in b.facts)  # what *can* be said still is


def test_company_targets_change_the_verdict(data):
    lax = CompanyProfile.from_dict({"name": "Lax Co", "targets": {"gross_margin_pct": {"value": 10, "direction": "at_least"}}})
    facts = {f.id: f for f in build_brief(data, company=lax).facts}
    assert "target" not in facts["coo.kpi.gross_margin_pct"].statement


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #

def test_api_demo_then_brief(client: TestClient):
    demo = client.post("/api/v1/copilot/demo")
    assert demo.status_code == 201
    body = demo.json()
    assert len(body["planted_issues"]) == 3

    res = client.post(f"/api/v1/copilot/{body['dataset_id']}/brief", json={})
    assert res.status_code == 200
    out = res.json()
    assert out["summary_source"] == "template"
    assert out["facts"] and "# Weekly brief" in out["markdown"]


def test_api_brief_unknown_dataset_is_404(client: TestClient):
    assert client.post("/api/v1/copilot/nope/brief", json={}).status_code == 404


def test_api_brief_with_llm_requested_but_offline_falls_back(client: TestClient):
    ds = client.post("/api/v1/copilot/demo").json()["dataset_id"]
    res = client.post(f"/api/v1/copilot/{ds}/brief", json={"use_llm": True})
    assert res.status_code == 200
    assert res.json()["summary_source"] == "template" and res.json()["llm_rejected"]


# --------------------------------------------------------------------------- #
# Early-warning drift and the live engine
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def world():
    frame, _ = generate(seed=11, end="2025-09-30")
    return frame


def test_drift_is_quiet_on_calm_days(world):
    for day in ("2025-05-20", "2025-07-14", "2025-08-10"):
        assert coo.detect_drift(prepare(world[world["order_date"] <= day])) == []


def test_drift_catches_the_planted_return_spike_within_three_days(world):
    # The West spike starts 2025-06-02. The weekly scan could not speak before ~06-08.
    first = {}
    for day in pd.date_range("2025-06-02", "2025-06-08"):
        found = coo.detect_drift(prepare(world[world["order_date"] <= day]))
        if any(f.evidence["group"] == "West" and f.evidence["metric"] == "return_rate_pct" for f in found):
            first[str(day.date())] = True
    assert min(first) <= "2025-06-05"


def test_drift_needs_enough_orders_to_speak(world):
    thin = prepare(world[(world["order_date"] <= "2025-06-05") & (world["region"] != "West")])
    rows = coo.drift_table(thin, min_rows=10**6)
    assert all(r["metric"] == "orders" for r in rows)  # rates are withheld on tiny samples


@pytest.fixture()
def engine():
    from app.services.copilot.live import LiveEngine
    return LiveEngine()


def test_each_tick_releases_exactly_one_day(engine):
    before, day = len(engine.released), engine.sim_date
    snap = engine.tick()
    assert snap["tick"] == 1 and engine.sim_date == day + pd.Timedelta(days=1)
    assert len(engine.released) - before == snap["orders_today"]


def test_injected_incident_is_detected_and_logged(engine):
    engine.inject("return_spike", "West", 10)
    seen = None
    for _ in range(8):
        snap = engine.tick()
        if any(a["id"] == "coo.drift.return_rate_pct.West" for a in snap["alerts"]):
            seen = snap["tick"]; break
    assert seen is not None and seen <= 6
    assert any(e["kind"] == "inject" for e in snap["events"]) and any(e["kind"] == "alert" for e in snap["events"])


def test_injection_only_touches_the_future(engine):
    engine.tick(); engine.tick()
    already = engine.released.copy()
    engine.inject("delivery_delay", "East", 5)
    assert engine.released.equals(already)


def test_editing_targets_rejudges_kpis_and_logs_it(engine):
    ids = lambda s: {a["id"] for a in s["alerts"]}
    assert "coo.kpi.gross_margin_pct" in ids(engine.snapshot())
    snap = engine.set_targets({"gross_margin_pct": {"value": 10, "direction": "at_least"}})
    assert "coo.kpi.gross_margin_pct" not in ids(snap)
    assert any(e["kind"] == "edit" for e in snap["events"])


def test_snapshot_is_valid_json_with_no_nan(engine):
    import json
    json.loads(json.dumps(engine.tick()), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))


def test_live_grounding_check_uses_current_facts(engine):
    engine.tick()
    bad = engine.check_text("Return rate stood at 77.7 percent [coo.kpi.return_rate_pct].")
    assert not bad.ok and 77.7 in bad.ungrounded


def test_api_live_endpoints(client: TestClient):
    base = "/api/v1/copilot/live"
    assert client.post(base + "/reset").status_code == 200
    assert client.get(base + "/stream?interval=0.2&max_ticks=2").text.count("data: ") == 2
    assert client.post(base + "/inject", json={"kind": "return_spike", "region": "West"}).status_code == 200
    assert client.post(base + "/inject", json={"kind": "nope", "region": "West"}).status_code == 422
    assert "<html" in client.get(base + "/dashboard").text
