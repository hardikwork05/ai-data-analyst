"""A live business: orders arrive day by day, and the whole pipeline re-runs.

The synthetic world is generated up front, then *released* one simulated day per
tick. Everything the dashboard shows after a tick is recomputed by the same
analyses used for the weekly brief — nothing is pre-baked.

Edits take effect on the next snapshot:
* targets      -> verdicts on every KPI change immediately
* incidents    -> a problem is injected into the days not yet released, so you
                  can watch the detector notice it
* what-ifs     -> run against the data released so far
"""

from __future__ import annotations

import threading
from copy import deepcopy

import numpy as np
import pandas as pd

from . import coo, cso
from .brief import _template_summary
from .company import DEMO_COMPANY, CompanyProfile, Target
from .facts import SEVERITY_ORDER, Fact, NotComputable, _native
from .grounding import GroundingReport, verify
from .schema import prepare
from .synthetic import generate

START_DATE = pd.Timestamp("2025-07-14")
END_DATE = pd.Timestamp("2025-09-30")
HEAVY_EVERY = 7  # ticks between the slower analyses (forecast, segments, matrix)

INCIDENTS = {
    "return_spike": "Return spike",
    "delivery_delay": "Delivery delay",
    "demand_drop": "Demand drop",
}
REGIONS = ["North", "South", "East", "West"]


class LiveEngine:
    def __init__(self, seed: int = 11) -> None:
        self._lock = threading.RLock()
        self._rng = np.random.default_rng(seed + 1000)
        world, _ = generate(seed=seed, end=END_DATE)
        world = world.sort_values(["order_date", "order_id"]).reset_index(drop=True)
        self.released = world[world["order_date"] < START_DATE].copy()
        self.pending = world[world["order_date"] >= START_DATE].copy()
        self.company: CompanyProfile = deepcopy(DEMO_COMPANY)
        self.tick_no = 0
        self.sim_date = START_DATE - pd.Timedelta(days=1)
        self.events: list[dict] = []
        self._alert_since: dict[str, int] = {}
        self._heavy: dict = {}
        self._heavy_tick = -999
        self._last_whatif: Fact | None = None
        self._new_orders: list[dict] = []
        self._log("start", f"Live feed started at {self.sim_date.date()} with {len(self.released):,} historical orders.")

    # ------------------------------------------------------------------ edits
    def _log(self, kind: str, text: str) -> None:
        self.events.append({"tick": self.tick_no, "date": str(self.sim_date.date()), "kind": kind, "text": text})
        self.events = self.events[-200:]

    def set_targets(self, targets: dict[str, dict], goals: list[str] | None = None) -> dict:
        with self._lock:
            new = {m: Target(float(spec["value"]), spec["direction"]) for m, spec in targets.items()}
            old = self.company.targets
            changed = [m for m in new if m not in old or old[m] != new[m]]
            self.company.targets = new
            if goals is not None:
                self.company.goals = list(goals)
            for m in changed:
                t = new[m]
                self._log("edit", f"Target for {m} set to {'≥' if t.direction == 'at_least' else '≤'} {t.value:g}.")
            return self.snapshot()

    def inject(self, kind: str, region: str, days: int = 10) -> dict:
        """Plant a problem in the days that have not happened yet."""
        if kind not in INCIDENTS:
            raise ValueError(f"unknown incident '{kind}'")
        if region not in REGIONS:
            raise ValueError(f"unknown region '{region}'")
        days = max(3, min(int(days), 21))
        with self._lock:
            first = self.sim_date + pd.Timedelta(days=1)
            last = self.sim_date + pd.Timedelta(days=days)
            mask = (
                (self.pending["region"] == region)
                & (self.pending["order_date"] >= first)
                & (self.pending["order_date"] <= last)
            )
            n = int(mask.sum())
            if kind == "return_spike":
                self.pending.loc[mask, "returned"] = (self._rng.random(n) < 0.24).astype(int)
            elif kind == "delivery_delay":
                self.pending.loc[mask, "delivery_days"] = 1 + self._rng.poisson(5.5, n)
            else:
                drop = self.pending.index[mask][self._rng.random(n) < 0.55]
                self.pending = self.pending.drop(drop)
            self._log(
                "inject",
                f"{INCIDENTS[kind]} injected in {region} for {first.date()} → {last.date()} "
                f"({n:,} upcoming orders affected). Watch whether it is caught.",
            )
            return self.snapshot()

    def whatif(self, category: str, change_pct: float) -> Fact:
        with self._lock:
            fact = cso.simulate_price_change(prepare(self.released), category, change_pct)
            self._last_whatif = fact
            self._log("whatif", f"What-if run: {category} price {change_pct:+g}%.")
            return fact

    def check_text(self, text: str) -> GroundingReport:
        with self._lock:
            return verify(text, self._all_facts(), require_citations=True)

    # ------------------------------------------------------------------- tick
    def tick(self) -> dict:
        """Release the next simulated day of orders and recompute everything."""
        with self._lock:
            day = self.sim_date + pd.Timedelta(days=1)
            rows = self.pending[self.pending["order_date"] == day]
            finished = self.pending.empty or day > END_DATE
            if not finished:
                self.released = pd.concat([self.released, rows], ignore_index=True)
                self.pending = self.pending[self.pending["order_date"] != day]
                self.sim_date = day
                self.tick_no += 1
                self._new_orders = [
                    {"id": r.order_id, "region": r.region, "category": r.category,
                     "revenue": float(r.revenue), "returned": int(r.returned)}
                    for r in rows.tail(14).itertuples()
                ]
            snap = self.snapshot()
            snap["finished"] = finished
            return snap

    # --------------------------------------------------------------- snapshot
    def _all_facts(self) -> list[Fact]:
        return list(self._facts_cache) if hasattr(self, "_facts_cache") else []

    def snapshot(self) -> dict:
        with self._lock:
            p = prepare(self.released)
            as_of = p.frame["order_date"].max().normalize()

            kpi = coo.kpi_snapshot(p, self.company)
            drift = coo.detect_drift(p)
            anomalies = coo.detect_anomalies(p)

            heavy_due = self.tick_no - self._heavy_tick >= HEAVY_EVERY or not self._heavy
            if heavy_due:
                self._heavy = self._run_heavy(p)
                self._heavy_tick = self.tick_no
            heavy = self._heavy

            facts = kpi + drift + anomalies + heavy["facts"]
            if self._last_whatif:
                facts.append(self._last_whatif)
            self._facts_cache = facts

            # Current alerts: early-warning drift plus KPIs off target or moving sharply.
            # Completed-week anomalies are history, listed separately.
            alerts = sorted(
                [f for f in drift + [k for k in kpi if k.severity != "info"] if f.severity != "info"],
                key=lambda f: (SEVERITY_ORDER[f.severity], f.id),
            )
            self._track_alerts(alerts)

            daily = (
                p.frame.set_index("order_date")
                .resample("D")
                .agg(revenue=("revenue", "sum"), orders=("revenue", "size"), returns=("returned", "sum"))
                .tail(75)
            )
            regions = self._region_cards(p)
            # The headline counts exactly what the Alerts panel shows, so the two cannot disagree.
            summary, _ = _template_summary(self.company, alerts, str(as_of.date()))

            return _native({
                "tick": self.tick_no,
                "finished": False,
                "sim_date": str(as_of.date()),
                "orders_total": int(len(p.frame)),
                "orders_today": int((p.frame["order_date"] == as_of).sum()),
                "revenue_today": float(p.frame.loc[p.frame["order_date"] == as_of, "revenue"].sum()),
                "company": {
                    "name": self.company.name, "goals": self.company.goals,
                    "targets": {m: {"value": t.value, "direction": t.direction} for m, t in self.company.targets.items()},
                },
                "summary": summary,
                "kpis": [f.to_dict() for f in kpi],
                "alerts": [dict(f.to_dict(), since_tick=self._alert_since.get(f.id, self.tick_no)) for f in alerts],
                "anomalies": [f.to_dict() for f in anomalies],
                "regions": regions,
                "daily": [{"date": str(i.date()), "revenue": float(r.revenue), "orders": int(r.orders), "returns": int(r.returns)} for i, r in daily.iterrows()],
                "forecast": heavy["forecast"],
                "segments": [f.to_dict() for f in heavy["segments"]],
                "matrix": [f.to_dict() for f in heavy["matrix"]],
                "abc": [f.to_dict() for f in heavy["abc"]],
                "skipped": heavy["skipped"],
                "whatif": self._last_whatif.to_dict() if self._last_whatif else None,
                "new_orders": self._new_orders,
                "events": self.events[-40:],
                "heavy_tick": self._heavy_tick,
                "fact_ids": [f.id for f in facts],
            })

    def _run_heavy(self, p) -> dict:
        out: dict = {"facts": [], "forecast": None, "segments": [], "matrix": [], "abc": [], "skipped": []}

        def run(name: str, key: str, fn):
            try:
                out[key] = fn()
            except NotComputable as exc:
                out["skipped"].append({"analysis": name, "reason": str(exc)})

        try:
            f, table = coo.forecast_revenue(p)
            out["forecast"] = {"facts": [x.to_dict() for x in f], "rows": table.to_dict("records")}
            out["facts"] += f
        except NotComputable as exc:
            out["skipped"].append({"analysis": "Revenue forecast", "reason": str(exc)})
        run("Customer segmentation", "segments", lambda: cso.rfm_segments(p)[0])
        run("Growth-margin matrix", "matrix", lambda: cso.growth_margin_matrix(p))
        run("Revenue concentration", "abc", lambda: cso.abc_analysis(p))
        for key in ("segments", "matrix", "abc"):
            out["facts"] += out[key]
        return out

    def _region_cards(self, p) -> list[dict]:
        cards = {r: {"region": r} for r in REGIONS}
        for row in coo.drift_table(p):
            card = cards.get(row["group"])
            if card is None:
                continue
            card[row["metric"]] = {
                "current": row["current"], "normal": row["normal"], "z": row["z"],
                "flag": abs(row["z"]) >= 4.0 and row["effect_pct"] >= 25.0 and (row["z"] > 0) == (row["bad"] == "up"),
            }
        return list(cards.values())

    def _track_alerts(self, alerts: list[Fact]) -> None:
        now = {a.id for a in alerts}
        for a in alerts:
            if a.id not in self._alert_since:
                self._alert_since[a.id] = self.tick_no
                self._log("alert", f"{a.severity.upper()} raised: {a.statement}")
        for gone in [i for i in self._alert_since if i not in now]:
            del self._alert_since[gone]
            self._log("clear", f"Cleared: {gone}")


_ENGINE: LiveEngine | None = None
_ENGINE_LOCK = threading.Lock()


def get_engine(reset: bool = False) -> LiveEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None or reset:
            _ENGINE = LiveEngine()
        return _ENGINE
