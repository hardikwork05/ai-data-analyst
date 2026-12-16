"""How early do the workforce alert rules catch a planted overload, and how often do they cry wolf?

Run:  python -m evaluation.workforce_benchmark
Each seed is a different simulated company. In the "stressed" run the Support team is overloaded from
working day 30 (mood falls, workload rises, output falls); in the "calm" run nobody is.
"""

from __future__ import annotations

import statistics
import warnings

from app.services.workforce import Workplace

warnings.filterwarnings("ignore")
TEAM_KINDS = {"morale_drop", "backlog", "kpi_shortfall"}
PERSON_KINDS = {"low_mood", "overload"}
SEEDS = range(1, 31)
DAYS = 18  # working days simulated after the 25-day history


def run(seed: int, stressed: bool) -> Workplace:
    w = Workplace(seed)
    if not stressed:
        w.stress["Support"] = None
    for _ in range(DAYS):
        w.advance_day()
    return w


def main() -> None:
    delays, missed = [], 0
    first_kind: dict[str, int] = {}
    for s in SEEDS:
        w = run(s, True)
        start = 30  # first stressed working day
        hit = [(w.days.index(a["day"]) + 1, a["kind"]) for a in w.alerts(1, True)
               if a["team"] == "Support" and a["kind"] in TEAM_KINDS | PERSON_KINDS and w.days.index(a["day"]) + 1 >= start]
        if not hit:
            missed += 1
            continue
        d, kind = min(hit)
        delays.append(d - start)
        first_kind[kind] = first_kind.get(kind, 0) + 1
    false_team = false_person = 0
    team_days = person_days = 0
    for s in SEEDS:
        w = run(s, False)
        al = w.alerts(1, True)
        false_team += sum(1 for a in al if a["kind"] in TEAM_KINDS)
        false_person += sum(1 for a in al if a["kind"] in PERSON_KINDS)
        team_days += len(w.days) * 4
        person_days += len(w.days) * 16
    n = len(SEEDS)
    print(f"Stressed runs ({n} seeds): detected {n - missed}/{n}")
    print(f"  detection delay after stress starts (working days): median {statistics.median(delays):.0f}, "
          f"min {min(delays)}, max {max(delays)}")
    print(f"  first alert kind: {first_kind}")
    print(f"Calm runs ({n} seeds, {len(w.days)} working days each):")
    print(f"  team-level false alerts: {false_team} ({false_team / n:.2f} per company)")
    print(f"  person-level false alerts (low mood, overload): {false_person} ({false_person / n:.2f} per company)")


if __name__ == "__main__":
    main()
