"""The 'personalised' part: what this company is trying to achieve.

A copilot that knows a retailer targets a 35% margin judges a 31% margin
differently from one that has no idea. Targets turn a number into a verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Direction = Literal["at_least", "at_most"]

#: Metrics where a rise is good (True) or bad (False).
HIGHER_IS_BETTER = {
    "revenue": True,
    "orders": True,
    "aov": True,
    "gross_margin_pct": True,
    "return_rate_pct": False,
    "avg_delivery_days": False,
}


@dataclass(frozen=True)
class Target:
    value: float
    direction: Direction

    def breached_by(self, actual: float) -> bool:
        return actual < self.value if self.direction == "at_least" else actual > self.value


@dataclass
class CompanyProfile:
    name: str = "The company"
    industry: str = "retail"
    currency: str = ""
    targets: dict[str, Target] = field(default_factory=dict)
    goals: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict) -> "CompanyProfile":
        targets = {
            metric: Target(float(spec["value"]), spec["direction"])
            for metric, spec in (raw.get("targets") or {}).items()
        }
        return cls(
            name=raw.get("name", "The company"),
            industry=raw.get("industry", "retail"),
            currency=raw.get("currency", ""),
            targets=targets,
            goals=list(raw.get("goals") or []),
        )


DEMO_COMPANY = CompanyProfile(
    name="Northwind Home & Lifestyle (demo)",
    industry="omnichannel retail",
    targets={
        "gross_margin_pct": Target(35.0, "at_least"),
        "return_rate_pct": Target(6.0, "at_most"),
        "avg_delivery_days": Target(4.0, "at_most"),
    },
    goals=["Grow revenue 15% year on year", "Hold gross margin at or above 35%"],
)
