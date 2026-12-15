"""Benchmark: does the COO engine find the problems we planted?

Run:  python -m evaluation.anomaly_benchmark

For each random seed we generate a different synthetic company with the same three
planted problems, run the anomaly detector over its *entire* history, and score it
against the known truth. This is the experiment behind the capstone's research
question — and it is reproducible: same seeds, same table.
"""

from __future__ import annotations

import itertools
import warnings

from app.services.copilot import coo
from app.services.copilot.schema import prepare
from app.services.copilot.synthetic import generate

warnings.filterwarnings("ignore")

TRUTH = {
    ("West", "return_rate_pct", "2025-06-08"), ("West", "return_rate_pct", "2025-06-15"),
    ("East", "avg_delivery_days", "2025-06-22"), ("East", "avg_delivery_days", "2025-06-29"),
    ("South", "orders", "2025-03-09"), ("South", "orders", "2025-03-16"),
}
SEEDS = [1, 2, 3, 4, 5, 6, 7, 8]


def run() -> list[dict]:
    prepared = [prepare(generate(seed=s)[0]) for s in SEEDS]
    rows = []
    for z, effect in itertools.product([3.5, 5.0, 7.0], [25.0]):
        precision = recall = flags = 0.0
        for p in prepared:
            found = {
                (f.evidence["group"], f.evidence["metric"], f.evidence["week_ending"])
                for f in coo.detect_anomalies(p, recent_weeks=None, z_threshold=z, min_effect_pct=effect)
            }
            tp = len(found & TRUTH)
            precision += tp / len(found) if found else 1.0
            recall += tp / len(TRUTH)
            flags += len(found)
        n = len(prepared)
        rows.append({"z_threshold": z, "min_effect_pct": effect, "precision": precision / n,
                     "recall": recall / n, "alerts_per_company": flags / n})
    return rows


if __name__ == "__main__":
    print(f"Anomaly detection vs planted truth — {len(SEEDS)} synthetic companies, {len(TRUTH)} planted weeks each\n")
    print(f"{'z >=':>6} {'effect >=':>10} {'precision':>10} {'recall':>8} {'alerts/run':>11}")
    for r in run():
        print(f"{r['z_threshold']:>6} {r['min_effect_pct']:>9}% {r['precision']:>10.2f} {r['recall']:>8.2f} {r['alerts_per_company']:>11.1f}")
