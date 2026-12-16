"""Record a run of the live engine for the replay dashboard.

Run:  python -m evaluation.record_live

Drives the *real* LiveEngine tick by tick, injects three incidents on a schedule,
and saves every snapshot. The replay dashboard plays them back, so what you see is
the genuine output of the pipeline, not a mock-up. Also writes the page itself
(the same live.html with its data source switched to the recording).
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

from app.services.copilot import cso
from app.services.copilot.facts import NotComputable
from app.services.copilot.live import LiveEngine
from app.services.copilot.schema import prepare

warnings.filterwarnings("ignore")

TICKS = 56
SCHEDULE = {3: ("return_spike", "West", 10), 16: ("delivery_delay", "East", 8), 30: ("demand_drop", "South", 8)}
CATEGORIES = ["Electronics", "Apparel", "Home", "Grocery"]
CHANGES = [-20, -10, 10, 20]
OUT = Path(__file__).resolve().parents[2] / "docs" / "live-demo"


def whatif_table(engine: LiveEngine) -> dict:
    p = prepare(engine.released)
    table: dict = {"__refused": {}}
    for cat in CATEGORIES:
        for pct in CHANGES:
            try:
                table[f"{cat}|{pct}"] = cso.simulate_price_change(p, cat, pct).to_dict()
            except NotComputable as exc:
                table["__refused"][cat] = str(exc)
    return table


def record() -> list[dict]:
    engine = LiveEngine()
    snaps = [engine.snapshot()]
    table = whatif_table(engine)
    snaps[0]["whatif_table"] = table
    for _ in range(TICKS):
        nxt = engine.tick_no + 1
        if nxt - 1 in SCHEDULE:  # inject just before the day it should start affecting
            engine.inject(*SCHEDULE[nxt - 1])
        snap = engine.tick()
        if snap["tick"] % 7 == 0:
            table = whatif_table(engine)
        snap["whatif_table"] = table
        snaps.append(snap)
    return snaps


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    snaps = record()
    # One snapshot per line inside a single JSON array: easy to diff and to read in parts.
    (OUT / "snapshots.json").write_text("[\n" + ",\n".join(json.dumps(s, separators=(",", ":")) for s in snaps) + "\n]")
    page = (Path(__file__).resolve().parents[1] / "app" / "static" / "live.html").read_text(encoding="utf-8")
    assert "/*MODE*/'live'/*END*/" in page
    (OUT / "index.html").write_text(page.replace("/*MODE*/'live'/*END*/", "'replay'"), encoding="utf-8")
    kb = (OUT / "snapshots.json").stat().st_size // 1024
    print(f"recorded {len(snaps)} snapshots ({kb} KB) -> {OUT}")
