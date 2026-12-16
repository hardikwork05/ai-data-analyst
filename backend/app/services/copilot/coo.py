"""COO engine: how is the business running, and what needs attention now?

Three analyses, each returning `Fact`s:

* `kpi_snapshot`      — the last 28 days against the 28 before, and against targets.
* `detect_anomalies`  — weekly metrics per region, flagging weeks that break pattern.
* `forecast_revenue`  — an 8-week outlook that reports how well it backtests.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .company import HIGHER_IS_BETTER, CompanyProfile
from .facts import Fact, NotComputable
from .schema import Prepared

WINDOW_DAYS = 28


def _metrics(frame: pd.DataFrame, has: set[str]) -> dict[str, float]:
    out: dict[str, float] = {"revenue": float(frame["revenue"].sum())}
    orders = frame["order_id"].nunique() if "order_id" in has else len(frame)
    out["orders"] = float(orders)
    out["aov"] = out["revenue"] / orders if orders else float("nan")
    if "profit" in has and out["revenue"]:
        out["gross_margin_pct"] = float(frame["profit"].sum() / out["revenue"] * 100)
    if "returned" in has:
        out["return_rate_pct"] = float(frame["returned"].mean() * 100)
    if "delivery_days" in has:
        out["avg_delivery_days"] = float(frame["delivery_days"].mean())
    return out


_LABELS = {
    "revenue": "Revenue",
    "orders": "Orders",
    "aov": "Average order value",
    "gross_margin_pct": "Gross margin (%)",
    "return_rate_pct": "Return rate (%)",
    "avg_delivery_days": "Average delivery time (days)",
}


def kpi_snapshot(p: Prepared, company: CompanyProfile) -> list[Fact]:
    """Latest 28 days vs the 28 before, judged against the company's own targets."""
    frame = p.frame
    as_of = frame["order_date"].max().normalize()
    cur_start = as_of - pd.Timedelta(days=WINDOW_DAYS - 1)
    prev_start = cur_start - pd.Timedelta(days=WINDOW_DAYS)

    cur = frame[frame["order_date"] >= cur_start]
    prev = frame[(frame["order_date"] >= prev_start) & (frame["order_date"] < cur_start)]
    if len(cur) < 30 or len(prev) < 30:
        raise NotComputable("fewer than 30 orders in a 28-day window")

    now, before = _metrics(cur, p.available), _metrics(prev, p.available)
    facts: list[Fact] = []
    for metric, value in now.items():
        prior = before.get(metric)
        change = (value - prior) / prior * 100 if prior else float("nan")
        good_is_up = HIGHER_IS_BETTER[metric]

        severity = "info"
        notes = []
        # Movement in the bad direction, scaled by how large it is.
        worse = (-change if good_is_up else change)
        if worse >= 20:
            severity = "alert"
        elif worse >= 10:
            severity = "watch"

        target = company.targets.get(metric)
        if target and target.breached_by(value):
            severity = "alert" if severity == "alert" else "watch"
            word = "below" if target.direction == "at_least" else "above"
            notes.append(f"{word} the target of {target.value:,.1f}")

        is_pct = metric.endswith("_pct")
        is_money_or_count = metric in ("revenue", "orders", "aov")
        shown = f"{value:,.0f}" if is_money_or_count else f"{value:,.1f}"
        prior_shown = f"{prior:,.0f}" if is_money_or_count else f"{prior:,.1f}"
        statement = (
            f"{_LABELS[metric]} for the 28 days to {as_of.date()} stood at {shown}, "
            f"{(f'{value - prior:+.1f} percentage points' if is_pct else f'{change:+.1f}%')} "
            f"versus the previous 28 days ({prior_shown})"
        )
        if notes:
            statement += "; " + ", ".join(notes)
        statement += "."

        evidence = {
            "as_of": str(as_of.date()),
            "current": round(value, 4),
            "previous": round(prior, 4),
            "change_pct": round(change, 2),
        }
        if target:
            evidence["target"] = target.value
        facts.append(
            Fact(
                id=f"coo.kpi.{metric}",
                domain="coo",
                kind="kpi",
                severity=severity,  # type: ignore[arg-type]
                statement=statement,
                evidence=evidence,
                method=f"{_LABELS[metric]} over {cur_start.date()}..{as_of.date()} compared with {prev_start.date()}..{(cur_start - pd.Timedelta(days=1)).date()}.",
            )
        )
    return facts


# --------------------------------------------------------------------------- #
# Anomalies
# --------------------------------------------------------------------------- #

_ANOMALY_METRICS = {
    # metric: (column, aggregation, bad direction, label, minimum rows per week)
    # Demand is tracked as order volume, not revenue: one big-ticket sale swings a
    # region's weekly revenue by half, which drowns out a genuine demand drop.
    "orders": ("revenue", "count", "down", "order volume", 1),
    "return_rate_pct": ("returned", "mean_pct", "up", "return rate (%)", 25),
    "avg_delivery_days": ("delivery_days", "mean", "up", "average delivery time (days)", 25),
}


def _weekly(frame: pd.DataFrame, column: str, agg: str, min_rows: int) -> pd.Series:
    indexed = frame.set_index("order_date")[column]
    grouped = indexed.resample("W")
    if agg == "sum":
        series = grouped.sum()
    elif agg == "count":
        series = grouped.count().astype(float)
    else:
        series = grouped.mean() * (100 if agg == "mean_pct" else 1)
    counts = grouped.count()
    # A week is only comparable if all of it has happened. Weeks run Monday to
    # Sunday and are labelled by their Sunday, so drop any label past the last
    # date we have — a trailing partial week would look like a collapse.
    complete = series.index <= frame["order_date"].max().normalize()
    keep = complete & (counts >= min_rows).to_numpy()
    return series[keep]


def _robust_z(series: pd.Series) -> pd.Series:
    """How unusual each point is, after removing the local level.

    Subtracting a rolling median removes trend and slow seasonality, so growth is
    not mistaken for an anomaly. The MAD-based z-score then resists being pulled
    around by the very outliers we are trying to find.
    """
    level = series.rolling(9, center=True, min_periods=5).median()
    resid = series - level
    mad = (resid - resid.median()).abs().median()
    if not np.isfinite(mad) or mad == 0:
        return pd.Series(0.0, index=series.index)
    return 0.6745 * (resid - resid.median()) / mad


def detect_anomalies(
    p: Prepared,
    *,
    z_threshold: float = 3.5,
    recent_weeks: int | None = 4,
    by: str = "region",
    min_effect_pct: float = 25.0,
) -> list[Fact]:
    """Weekly outliers per region. `recent_weeks=None` scans all history.

    A point must be both statistically unusual (robust z) *and* practically
    large (at least `min_effect_pct` away from its normal level). Statistics
    alone flag tiny wobbles in very stable metrics; size alone flags noise in
    volatile ones. Requiring both is what keeps the alert list short enough to
    be read.
    """
    p.need(by)
    facts: list[Fact] = []
    for metric, (column, agg, bad, label, min_rows) in _ANOMALY_METRICS.items():
        if column not in p.available:
            continue
        for group, sub in p.frame.groupby(by):
            series = _weekly(sub, column, agg, min_rows)
            if len(series) < 20:
                continue
            z = _robust_z(series)
            window = series.index[-recent_weeks:] if recent_weeks else series.index
            for week_end in window:
                score = float(z.loc[week_end])
                if abs(score) < z_threshold:
                    continue
                direction = "up" if score > 0 else "down"
                is_bad = direction == bad
                level = series.rolling(9, center=True, min_periods=5).median().loc[week_end]
                effect = abs(series.loc[week_end] - level) / abs(level) * 100 if level else 0.0
                if effect < min_effect_pct:
                    continue
                facts.append(
                    Fact(
                        id=f"coo.anomaly.{metric}.{group}.{week_end.date()}",
                        domain="coo",
                        kind="anomaly",
                        severity="alert" if is_bad else "watch",
                        statement=(
                            f"{group}: {label} for the week ending {week_end.date()} was "
                            f"{series.loc[week_end]:,.1f} against a normal level of "
                            f"{level:,.1f} (robust z-score {score:+.1f})."
                        ),
                        evidence={
                            "group": group,
                            "metric": metric,
                            "week_ending": str(week_end.date()),
                            "value": round(float(series.loc[week_end]), 3),
                            "normal_level": round(float(level), 3),
                            "robust_z": round(score, 2),
                            "effect_pct": round(float(effect), 1),
                        },
                        method=(
                            f"Weekly {label} per {by}; local level = 9-week rolling median; "
                            f"flagged when the robust (MAD) z-score of the residual reaches {z_threshold} and the value is at least {min_effect_pct:g}% from that level."
                        ),
                    )
                )
    return facts


# --------------------------------------------------------------------------- #
# Forecast
# --------------------------------------------------------------------------- #

def forecast_revenue(p: Prepared, horizon_weeks: int = 8) -> tuple[list[Fact], pd.DataFrame]:
    """Damped-trend exponential smoothing, with an honest backtest.

    The forecast is only worth showing if we can say how well the same method
    would have done on weeks it had not seen. So we hold out the last weeks,
    compare against a naive baseline, and report both.
    """
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    weekly = _weekly(p.frame, "revenue", "sum", 1)
    if len(weekly) < 26:
        raise NotComputable("need at least 26 full weeks of history to forecast")

    hold = max(4, min(8, len(weekly) // 4))
    train, test = weekly.iloc[:-hold], weekly.iloc[-hold:]

    def fit(series: pd.Series):
        return ExponentialSmoothing(
            series, trend="add", damped_trend=True, seasonal=None,
            initialization_method="estimated",
        ).fit()

    pred = fit(train).forecast(hold)
    mape = float((np.abs(test.values - pred.values) / test.values).mean() * 100)
    naive = float(train.iloc[-4:].mean())
    naive_mape = float((np.abs(test.values - naive) / test.values).mean() * 100)

    model = fit(weekly)
    fc = model.forecast(horizon_weeks)
    sigma = float(np.std(model.resid, ddof=1))
    steps = np.arange(1, horizon_weeks + 1)
    out = pd.DataFrame(
        {
            "week_ending": fc.index.date.astype(str),
            "forecast": fc.values.round(0),
            "low": (fc.values - 1.96 * sigma * np.sqrt(steps)).round(0),
            "high": (fc.values + 1.96 * sigma * np.sqrt(steps)).round(0),
        }
    )

    last = float(weekly.iloc[-horizon_weeks:].sum())
    nxt = float(fc.sum())
    change = (nxt - last) / last * 100
    beats = mape < naive_mape
    facts = [
        Fact(
            id="coo.forecast.revenue",
            domain="coo",
            kind="forecast",
            severity="watch" if change <= -10 else "info",
            statement=(
                f"Revenue over the next {horizon_weeks} weeks is forecast at {nxt:,.0f}, "
                f"{change:+.1f}% versus the last {horizon_weeks} weeks ({last:,.0f})."
            ),
            evidence={
                "horizon_weeks": horizon_weeks,
                "forecast_total": round(nxt, 0),
                "last_total": round(last, 0),
                "change_pct": round(change, 2),
            },
            method="Damped-trend exponential smoothing (Holt) on weekly revenue; the 95% band assumes roughly normal errors and widens with sqrt(horizon).",
        ),
        Fact(
            id="coo.forecast.backtest",
            domain="coo",
            kind="forecast_quality",
            severity="info" if beats else "watch",
            statement=(
                f"Backtest on the last {hold} weeks: forecast error was {mape:.1f}% (MAPE) "
                f"against {naive_mape:.1f}% for a naive average, so the model "
                f"{'beats' if beats else 'does not beat'} the naive baseline."
            ),
            evidence={
                "holdout_weeks": hold,
                "mape_pct": round(mape, 2),
                "naive_mape_pct": round(naive_mape, 2),
            },
            method="Train on all but the last weeks, forecast them, compare with actuals; naive = mean of the last 4 training weeks.",
        ),
    ]
    return facts, out


# --------------------------------------------------------------------------- #
# Early-warning drift (for live monitoring)
# --------------------------------------------------------------------------- #

_DRIFT_METRICS = {
    # metric: (label, bad direction)
    "return_rate_pct": ("return rate (%)", "up"),
    "avg_delivery_days": ("average delivery time (days)", "up"),
    "orders": ("order volume", "down"),
}


def drift_table(
    p: Prepared,
    *,
    window_days: int = 7,
    baseline_days: int = 120,
    min_rows: int = 15,
    by: str = "region",
) -> list[dict]:
    """The latest rolling window per group, compared with its own recent past.

    The weekly anomaly scan cannot speak until a week is complete. This looks at
    the trailing `window_days` ending today, and asks how unusual that is against
    the same window sliding over the previous `baseline_days`. A sudden problem
    therefore shows up within a few days rather than at the end of the week.
    """
    p.need(by)
    frame = p.frame
    as_of = frame["order_date"].max().normalize()
    rows: list[dict] = []
    for group, sub in frame.groupby(by):
        idx = pd.date_range(as_of - pd.Timedelta(days=baseline_days + window_days), as_of, freq="D")
        s = sub.set_index("order_date")
        parts = {"n": s["revenue"].resample("D").size()}
        if "returned" in p.available:
            parts["ret"] = s["returned"].resample("D").sum()
        if "delivery_days" in p.available:
            parts["dsum"] = s["delivery_days"].resample("D").sum()
        daily = pd.DataFrame(parts).reindex(idx, fill_value=0)
        roll = daily.rolling(window_days).sum()
        enough = roll["n"] >= min_rows

        series: dict[str, pd.Series] = {"orders": roll["n"].astype(float)}
        if "ret" in roll:
            series["return_rate_pct"] = (roll["ret"] / roll["n"] * 100).where(enough)
        if "dsum" in roll:
            series["avg_delivery_days"] = (roll["dsum"] / roll["n"]).where(enough)

        for metric, values in series.items():
            label, bad = _DRIFT_METRICS[metric]
            current = values.loc[as_of]
            base = values.loc[: as_of - pd.Timedelta(days=window_days)].dropna()
            if len(base) < 30 or pd.isna(current):
                continue
            med = float(base.median())
            mad = float((base - med).abs().median())
            scale = max(1.4826 * mad, 0.05 * abs(med), 1e-9)
            z = (float(current) - med) / scale
            effect = abs(float(current) - med) / abs(med) * 100 if med else 0.0
            rows.append({
                "group": str(group), "metric": metric, "label": label, "bad": bad,
                "current": float(current), "normal": med, "z": z, "effect_pct": effect,
                "window_days": window_days, "as_of": str(as_of.date()),
            })
    return rows


def detect_drift(
    p: Prepared,
    *,
    z_threshold: float = 4.0,
    min_effect_pct: float = 25.0,
    **kwargs,
) -> list[Fact]:
    """Early warnings: groups whose latest window is far from their normal."""
    facts: list[Fact] = []
    for r in drift_table(p, **kwargs):
        if abs(r["z"]) < z_threshold or r["effect_pct"] < min_effect_pct:
            continue
        direction = "up" if r["z"] > 0 else "down"
        facts.append(
            Fact(
                id=f"coo.drift.{r['metric']}.{r['group']}",
                domain="coo",
                kind="drift",
                severity="alert" if direction == r["bad"] else "watch",
                statement=(
                    f"{r['group']}: {r['label']} over the last {r['window_days']} days is "
                    f"{r['current']:,.1f} against a normal {r['normal']:,.1f} "
                    f"(robust z-score {r['z']:+.1f}) — early warning."
                ),
                evidence={
                    "group": r["group"], "metric": r["metric"], "current": round(r["current"], 3),
                    "normal_level": round(r["normal"], 3), "robust_z": round(r["z"], 2),
                    "effect_pct": round(r["effect_pct"], 1), "window_days": r["window_days"],
                    "as_of": r["as_of"],
                },
                method=(
                    f"Trailing {r['window_days']}-day {r['label']} per group, compared with the same "
                    "window slid over the previous 120 days; flagged on robust (MAD) z-score and size."
                ),
            )
        )
    return facts
