"""CSO engine: where should the company put its effort?

Four classic strategy tools, each computed from the company's own data:

* `rfm_segments`          — who are the customers worth protecting, and who is slipping away?
* `abc_analysis`          — how concentrated is revenue (Pareto)?
* `growth_margin_matrix`  — which categories are stars, cash cows, question marks, dogs?
* `price_elasticity` / `simulate_price_change` — what happens if we move a price?

The last one refuses to answer when the data cannot support an estimate. A
what-if tool that always returns a confident number is worse than none.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .facts import Fact, NotComputable
from .schema import Prepared


# --------------------------------------------------------------------------- #
# RFM customer segmentation
# --------------------------------------------------------------------------- #

_TIERS = ["Champions", "Loyal", "Occasional", "Lapsed"]


def rfm_segments(p: Prepared, k: int = 4) -> tuple[list[Fact], pd.DataFrame]:
    """Recency, Frequency, Monetary value -> k-means -> ranked tiers.

    Features are log-transformed (spend is heavy-tailed) and standardised so no
    one of them dominates. Clusters are then *ranked* by a combined score and
    named by rank, so the labels are a ranking of value, not a claim about
    psychology.
    """
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler

    p.need("customer_id")
    frame = p.frame
    as_of = frame["order_date"].max().normalize()
    orders_col = "order_id" if "order_id" in p.available else "revenue"
    rfm = frame.groupby("customer_id").agg(
        recency=("order_date", lambda s: (as_of - s.max()).days),
        frequency=(orders_col, "nunique" if orders_col == "order_id" else "count"),
        monetary=("revenue", "sum"),
    )
    if len(rfm) < 50:
        raise NotComputable("fewer than 50 customers; segmentation would be unreliable")

    X = StandardScaler().fit_transform(np.log1p(rfm[["recency", "frequency", "monetary"]]))
    model = KMeans(n_clusters=k, n_init=10, random_state=0).fit(X)
    rfm["cluster"] = model.labels_

    # Value score of each cluster centre: recent, frequent, high-spending is best.
    centres = model.cluster_centers_
    score = -centres[:, 0] + centres[:, 1] + centres[:, 2]
    order = np.argsort(-score)
    names = {int(c): _TIERS[rank] if rank < len(_TIERS) else f"Tier {rank + 1}" for rank, c in enumerate(order)}
    rfm["segment"] = rfm["cluster"].map(names)

    total_rev = rfm["monetary"].sum()
    summary = (
        rfm.groupby("segment")
        .agg(
            customers=("monetary", "size"),
            revenue=("monetary", "sum"),
            avg_recency_days=("recency", "mean"),
            avg_orders=("frequency", "mean"),
        )
        .reindex([t for t in _TIERS if t in set(rfm["segment"])])
    )
    summary["customer_share_pct"] = summary["customers"] / len(rfm) * 100
    summary["revenue_share_pct"] = summary["revenue"] / total_rev * 100

    facts: list[Fact] = []
    for seg, row in summary.iterrows():
        sev = "info"
        if seg == "Lapsed" and row["customer_share_pct"] >= 15:
            sev = "watch"
        facts.append(
            Fact(
                id=f"cso.rfm.{str(seg).lower()}",
                domain="cso",
                kind="segment",
                severity=sev,  # type: ignore[arg-type]
                statement=(
                    f"{seg}: {int(row['customers']):,} customers "
                    f"({row['customer_share_pct']:.1f}% of customers) generate "
                    f"{row['revenue_share_pct']:.1f}% of revenue; on average they last ordered "
                    f"{row['avg_recency_days']:.0f} days ago and placed {row['avg_orders']:.1f} orders."
                ),
                evidence={
                    "segment": seg,
                    "customers": int(row["customers"]),
                    "customer_share_pct": round(float(row["customer_share_pct"]), 2),
                    "revenue_share_pct": round(float(row["revenue_share_pct"]), 2),
                    "avg_recency_days": round(float(row["avg_recency_days"]), 1),
                    "avg_orders": round(float(row["avg_orders"]), 2),
                },
                method=f"k-means (k={k}, seed 0) on standardised log(recency, frequency, monetary) per customer as of {as_of.date()}; clusters ranked by recency-low, frequency-high, spend-high.",
            )
        )
    return facts, rfm.reset_index()


# --------------------------------------------------------------------------- #
# Pareto / ABC
# --------------------------------------------------------------------------- #

def abc_analysis(p: Prepared, by: str = "product") -> list[Fact]:
    p.need(by)
    rev = p.frame.groupby(by)["revenue"].sum().sort_values(ascending=False)
    if len(rev) < 5:
        raise NotComputable(f"fewer than 5 distinct values of {by}")
    share = rev.cumsum() / rev.sum() * 100
    n_a = int((share.shift(fill_value=0) < 80).sum())
    n_ab = int((share.shift(fill_value=0) < 95).sum())
    n = len(rev)
    top_share = float(rev.iloc[:n_a].sum() / rev.sum() * 100)
    return [
        Fact(
            id=f"cso.abc.{by}",
            domain="cso",
            kind="concentration",
            severity="watch" if n_a / n <= 0.15 else "info",
            statement=(
                f"{n_a} of {n} {by}s ({n_a / n * 100:.0f}%) generate {top_share:.1f}% of revenue "
                f"(class A); {n_ab - n_a} more reach 95% (class B); the remaining {n - n_ab} "
                f"({(n - n_ab) / n * 100:.0f}%) are class C. Top {by}: {rev.index[0]} "
                f"at {rev.iloc[0] / rev.sum() * 100:.1f}% of revenue."
            ),
            evidence={
                "dimension": by, "total": n, "class_a_count": n_a, "class_b_count": n_ab - n_a,
                "class_c_count": n - n_ab, "class_a_revenue_share_pct": round(top_share, 2),
                "top_item": str(rev.index[0]),
                "top_item_share_pct": round(float(rev.iloc[0] / rev.sum() * 100), 2),
            },
            method=f"{by}s ranked by revenue; class A = items needed to reach 80% cumulative revenue, B = up to 95%, C = the rest.",
        )
    ]


# --------------------------------------------------------------------------- #
# Growth-margin matrix
# --------------------------------------------------------------------------- #

def growth_margin_matrix(p: Prepared, by: str = "category", window_days: int = 180) -> list[Fact]:
    """BCG-style matrix on measured growth and margin, relative to the whole business."""
    p.need(by, "profit")
    frame = p.frame
    as_of = frame["order_date"].max().normalize()
    cur_start = as_of - pd.Timedelta(days=window_days - 1)
    prev_start = cur_start - pd.Timedelta(days=window_days)
    if frame["order_date"].min() > prev_start:
        raise NotComputable(f"need {2 * window_days} days of history to measure {window_days}-day growth")

    cur = frame[frame["order_date"] >= cur_start]
    prev = frame[(frame["order_date"] >= prev_start) & (frame["order_date"] < cur_start)]
    g_cur, g_prev = cur.groupby(by)["revenue"].sum(), prev.groupby(by)["revenue"].sum()
    growth = ((g_cur - g_prev) / g_prev * 100).dropna()
    margin = cur.groupby(by)["profit"].sum() / g_cur * 100

    all_growth = (cur["revenue"].sum() - prev["revenue"].sum()) / prev["revenue"].sum() * 100
    all_margin = cur["profit"].sum() / cur["revenue"].sum() * 100

    facts: list[Fact] = []
    for name in growth.index:
        gr, mg = float(growth[name]), float(margin[name])
        hi_g, hi_m = gr >= all_growth, mg >= all_margin
        quad = {(True, True): "Star", (False, True): "Cash cow", (True, False): "Question mark", (False, False): "Dog"}[(hi_g, hi_m)]
        advice = {
            "Star": "grow and protect it",
            "Cash cow": "defend share and harvest the cash",
            "Question mark": "growing but thin on margin — fix unit economics before scaling",
            "Dog": "shrinking and low margin — reprice, restructure or exit",
        }[quad]
        if quad == "Cash cow" and gr < -10:
            advice = "margin is healthy but volume is falling fast — find out why before harvesting"
        sev = "watch" if quad == "Dog" or (quad == "Cash cow" and gr < -10) else "info"
        facts.append(
            Fact(
                id=f"cso.matrix.{by}.{name}",
                domain="cso",
                kind="portfolio",
                severity=sev,  # type: ignore[arg-type]
                statement=(
                    f"{name} is a {quad}: revenue {gr:+.1f}% over the last {window_days} days "
                    f"(business overall {all_growth:+.1f}%) at a {mg:.1f}% gross margin "
                    f"(business overall {all_margin:.1f}%) — {advice}."
                ),
                evidence={
                    "item": str(name), "quadrant": quad, "growth_pct": round(gr, 2),
                    "margin_pct": round(mg, 2), "overall_growth_pct": round(float(all_growth), 2),
                    "overall_margin_pct": round(float(all_margin), 2),
                },
                method=f"Revenue growth: last {window_days} days vs the {window_days} before. Margin: profit/revenue over the last {window_days} days. Quadrant vs whole-business growth and margin.",
            )
        )
    return facts


# --------------------------------------------------------------------------- #
# Price elasticity and what-if
# --------------------------------------------------------------------------- #

def price_elasticity(p: Prepared, category: str, by: str = "category") -> dict:
    """Log-log demand regression: how much does volume move when price moves?

    log(weekly units) = e * log(weekly price index) + smooth_baseline(time)

    The baseline is included deliberately. Without it, a category that is growing
    while its price drifts would show a fake relationship. We only return an
    estimate when it is statistically distinguishable from zero.
    """
    p.need(by, "quantity", "revenue")
    sub = p.frame[p.frame[by] == category]
    if "discount_pct" in p.available:
        # Price index = 1 - average discount depth (unit-weighted). It moves only
        # when pricing moves, not when the product mix does. Revenue / units would
        # mostly measure *which products sold*, and that contaminates the estimate.
        sub = sub.assign(_w=sub["quantity"], _d=sub["discount_pct"].fillna(0) * sub["quantity"])
        weekly = sub.set_index("order_date").resample("W").agg(units=("quantity", "sum"), _d=("_d", "sum"))
        weekly = weekly[weekly["units"] > 0]
        price = 1 - (weekly["_d"] / weekly["units"]) / 100
        price_basis = "discount depth (mix-neutral price index)"
    else:
        weekly = sub.set_index("order_date").resample("W").agg(units=("quantity", "sum"), revenue=("revenue", "sum"))
        weekly = weekly[weekly["units"] > 0]
        price = weekly["revenue"] / weekly["units"]
        price_basis = "realised average price (mix-sensitive: treat with caution)"
    if len(weekly) < 40:
        raise NotComputable(f"only {len(weekly)} weeks of {category} sales; need at least 40")
    cv = float(price.std() / price.mean())
    if cv < 0.02:
        raise NotComputable(f"{category} prices barely varied (variation {cv * 100:.1f}%), so demand response cannot be measured")

    # A flexible slow-moving baseline (spline in time) absorbs growth, decline and
    # seasonal surges; the elasticity is then identified from week-to-week price
    # changes around that baseline. A straight-line trend cannot absorb a
    # compounding trend plus a holiday surge, and understated the effect badly.
    import statsmodels.formula.api as smf

    data = pd.DataFrame({"log_units": np.log(weekly["units"].to_numpy()), "log_price": np.log(price.to_numpy()), "t": np.arange(len(weekly))})
    spline_df = int(min(8, max(4, len(weekly) // 9)))
    fit = smf.ols(f"log_units ~ log_price + bs(t, df={spline_df})", data).fit()
    e = float(fit.params["log_price"])
    lo, hi = (float(v) for v in fit.conf_int().loc["log_price"])
    pval = float(fit.pvalues["log_price"])
    if pval >= 0.05 or e >= 0:
        raise NotComputable(
            f"no reliable price effect found for {category} (elasticity {e:+.2f}, p={pval:.2f}); "
            "any what-if would be a guess"
        )
    return {"price_basis": price_basis, "category": category, "elasticity": e, "ci_low": lo, "ci_high": hi, "p_value": pval, "r2": float(fit.rsquared), "weeks": len(weekly)}


def simulate_price_change(p: Prepared, category: str, change_pct: float, by: str = "category") -> Fact:
    """What happens to revenue and profit if this category's price moves by `change_pct`?"""
    p.need("cost")
    est = price_elasticity(p, category, by)
    e, e_lo, e_hi = est["elasticity"], est["ci_low"], est["ci_high"]

    recent = p.frame[(p.frame[by] == category) & (p.frame["order_date"] >= p.frame["order_date"].max() - pd.Timedelta(days=56))]
    rev0, cost0 = float(recent["revenue"].sum()), float(recent["cost"].sum())
    if rev0 <= 0:
        raise NotComputable(f"no recent {category} sales to base a projection on")

    c = change_pct / 100

    def outcome(elast: float) -> tuple[float, float]:
        vol = (1 + c) ** elast
        rev = rev0 * (1 + c) * vol
        profit = rev - cost0 * vol
        return rev, profit

    rev_mid, prof_mid = outcome(e)
    # Bounds from the elasticity's confidence interval, in either order.
    pts = [outcome(e_lo), outcome(e_hi)]
    prof_lo, prof_hi = min(x[1] for x in pts), max(x[1] for x in pts)
    prof0 = rev0 - cost0
    d_rev = (rev_mid - rev0) / rev0 * 100
    d_prof = (prof_mid - prof0) / prof0 * 100 if prof0 > 0 else float("nan")
    better = prof_mid > prof0
    return Fact(
        id=f"cso.scenario.price.{category}.{change_pct:+g}",
        domain="cso",
        kind="scenario",
        severity="info",
        statement=(
            f"If {category} prices change by {change_pct:+g}%: estimated elasticity is {e:.2f} "
            f"(95% range {e_lo:.2f} to {e_hi:.2f}), so revenue would move {d_rev:+.1f}% and "
            f"profit {d_prof:+.1f}% over an eight-week base — profit "
            f"{'improves' if better else 'worsens'}; plausible profit range "
            f"{prof_lo:,.0f} to {prof_hi:,.0f} against {prof0:,.0f} today."
        ),
        evidence={
            "category": category, "price_change_pct": change_pct, "elasticity": round(e, 3),
            "elasticity_ci_low": round(e_lo, 3), "elasticity_ci_high": round(e_hi, 3),
            "revenue_change_pct": round(d_rev, 2), "profit_change_pct": round(d_prof, 2),
            "profit_baseline": round(prof0, 0), "profit_low": round(prof_lo, 0), "profit_high": round(prof_hi, 0),
            "weeks_of_data": est["weeks"], "p_value": round(est["p_value"], 4), "price_basis": est["price_basis"],
        },
        method="Constant-elasticity demand from a log-log regression of weekly units on a weekly price index with a flexible (spline) time baseline; applied to the last 8 weeks of revenue and cost. Assumes unit cost is unchanged and competitors do not react.",
    )
