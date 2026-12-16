"""A reproducible demo company with problems planted on known dates.

Why synthetic: when we plant a return-rate spike in the West region in June 2025,
we *know* the right answer. That lets us measure, rather than assert, whether the
copilot finds it — which is the evaluation in the capstone's research question.

Everything is seeded; the same seed always yields the same company.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

START = pd.Timestamp("2024-01-01")
END = pd.Timestamp("2025-06-30")

REGIONS = {"North": 1.0, "South": 0.8, "East": 0.9, "West": 1.1}

# category: (weight, trend per day, true price elasticity, cost ratio, base prices)
CATEGORIES = {
    "Electronics": (0.22, +0.0010, -1.8, 0.78, [199, 349, 549, 899]),
    "Apparel": (0.30, +0.0002, -1.2, 0.45, [25, 40, 65, 110]),
    "Home": (0.28, -0.0012, -0.7, 0.62, [30, 55, 90, 160]),
    "Grocery": (0.20, 0.0, -0.4, 0.82, [4, 8, 12, 18]),
}


@dataclass(frozen=True)
class PlantedIssue:
    kind: str
    region: str
    metric: str
    start: str
    end: str


PLANTED = [
    PlantedIssue("return_spike", "West", "return_rate_pct", "2025-06-02", "2025-06-15"),
    PlantedIssue("delivery_delay", "East", "avg_delivery_days", "2025-06-16", "2025-06-29"),
    PlantedIssue("demand_drop", "South", "revenue", "2025-03-03", "2025-03-16"),
]


def generate(seed: int = 7, end: pd.Timestamp | str = END) -> tuple[pd.DataFrame, list[PlantedIssue]]:
    """`end` can run past the default so a live feed has future days to release."""
    rng = np.random.default_rng(seed)
    days = pd.date_range(START, pd.Timestamp(end), freq="D")
    n_customers = 1500

    weight = rng.lognormal(0.0, 1.0, n_customers)
    # 20% of customers stop buying at some point, so a 'lapsed' tier genuinely exists.
    lapses = rng.random(n_customers) < 0.20
    lapse_day = np.where(lapses, rng.integers(120, len(days) - 60, n_customers), 10**6)

    cat_names = list(CATEGORIES)
    cat_weight = np.array([CATEGORIES[c][0] for c in cat_names])

    # Weekly promo discounts per category: the price variation that lets us
    # estimate elasticity honestly. Independent of the trend and of each other.
    n_weeks = (len(days) // 7) + 2
    promo = {
        c: rng.choice([0, 0, 0, 5, 10, 20], size=n_weeks) for c in cat_names
    }

    rows: list[dict] = []
    order_id = 0
    for t, day in enumerate(days):
        week = t // 7
        dow = 1.15 if day.day_of_week >= 5 else 1.0
        season = 1.35 if day.month in (11, 12) else 1.0
        growth = 1 + 0.0004 * t

        active = (lapse_day > t).astype(float)
        p_cust = weight * active
        p_cust /= p_cust.sum()

        for region, r_scale in REGIONS.items():
            demand = 11 * r_scale * dow * season * growth
            if region == "South" and pd.Timestamp("2025-03-03") <= day <= pd.Timestamp("2025-03-16"):
                demand *= 0.45
            disc_by_cat = np.array([promo[c][week] for c in cat_names])
            elast = np.array([CATEGORIES[c][2] for c in cat_names])
            trend = np.array([1 + CATEGORIES[c][1] * t for c in cat_names])
            # Each category's order volume responds to its own promo with exactly
            # the planted elasticity: volume ∝ (1 - discount) ** elasticity.
            lam = demand * cat_weight * trend * (1 - disc_by_cat / 100) ** elast
            per_cat = rng.poisson(lam)
            n = int(per_cat.sum())
            if n == 0:
                continue
            cats = np.repeat(np.arange(len(cat_names)), per_cat)
            custs = rng.choice(n_customers, size=n, p=p_cust)

            spike = region == "West" and pd.Timestamp("2025-06-02") <= day <= pd.Timestamp("2025-06-15")
            p_return = 0.24 if spike else 0.04
            late = region == "East" and pd.Timestamp("2025-06-16") <= day <= pd.Timestamp("2025-06-29")
            delivery_mean = 6.5 if late else 2.5

            for k in range(n):
                ci = cats[k]
                cname = cat_names[ci]
                prices = CATEGORIES[cname][4]
                base = float(rng.choice(prices))
                disc = float(disc_by_cat[ci])
                qty = int(rng.integers(1, 4))
                order_id += 1
                rows.append(
                    {
                        "order_id": f"O{order_id:06d}",
                        "order_date": day,
                        "region": region,
                        "category": cname,
                        "product": f"{cname[:3].upper()}-{prices.index(base) + 1}",
                        "customer_id": f"C{custs[k]:04d}",
                        "quantity": qty,
                        "unit_price": base,
                        "unit_cost": round(base * CATEGORIES[cname][3], 2),
                        "discount_pct": disc,
                        "returned": int(rng.random() < p_return),
                        "delivery_days": int(1 + rng.poisson(delivery_mean - 1)),
                    }
                )

    frame = pd.DataFrame(rows)
    frame["revenue"] = (
        frame["quantity"] * frame["unit_price"] * (1 - frame["discount_pct"] / 100)
    ).round(2)
    frame["cost"] = (frame["quantity"] * frame["unit_cost"]).round(2)
    return frame, PLANTED
