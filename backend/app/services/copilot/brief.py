"""The weekly executive brief: the AI COO's main product.

Pipeline:  data -> analyses -> Facts -> (template | local LLM) -> verified prose.

The language model is optional and sandboxed: it only ever sees facts, it may
only restate them, and `grounding.verify` rejects its output if a single figure
was invented. With no model at all, the template produces the same brief.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from . import coo, cso
from .company import DEMO_COMPANY, CompanyProfile
from .facts import SEVERITY_ORDER, Fact, NotComputable
from .grounding import GroundingReport, verify
from .schema import ColumnMap, Prepared, prepare

LLM = Callable[[str], str]


@dataclass
class Brief:
    company: str
    as_of: str
    summary: str
    #: "template" or "llm". If an LLM was tried and rejected, `llm_rejected` says why.
    summary_source: str
    facts: list[Fact]
    skipped: list[tuple[str, str]]
    forecast: list[dict]
    grounding: GroundingReport | None = None
    llm_rejected: str | None = None
    data_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "company": self.company,
            "as_of": self.as_of,
            "summary": self.summary,
            "summary_source": self.summary_source,
            "llm_rejected": self.llm_rejected,
            "grounding": None if self.grounding is None else {
                "ok": self.grounding.ok, "checked": self.grounding.checked,
                "ungrounded": self.grounding.ungrounded,
                "misattributed": self.grounding.misattributed,
                "uncited": self.grounding.uncited},
            "facts": [f.to_dict() for f in self.facts],
            "skipped": [{"analysis": a, "reason": r} for a, r in self.skipped],
            "forecast": self.forecast,
            "data_notes": self.data_notes,
            "markdown": self.markdown(),
        }

    def markdown(self) -> str:
        lines = [f"# Weekly brief — {self.company}", f"*Data to {self.as_of}*", "", "## Summary", self.summary, ""]
        sections = [
            ("Needs attention", [f for f in self.facts if f.severity == "alert"]),
            ("Keep an eye on", [f for f in self.facts if f.severity == "watch"]),
            ("Operations — COO view", [f for f in self.facts if f.severity == "info" and f.domain == "coo"]),
            ("Strategy — CSO view", [f for f in self.facts if f.severity == "info" and f.domain == "cso"]),
        ]
        for title, items in sections:
            if items:
                lines += [f"## {title}"] + [f"- {f.statement}" for f in items] + [""]
        if self.skipped:
            lines += ["## Could not assess"] + [f"- {a}: {r}." for a, r in self.skipped] + [""]
        lines += ["---", "*Every figure above was computed from the data by code; method for each is in the facts list.*"]
        return "\n".join(lines)


def _template_summary(company: CompanyProfile, facts: list[Fact], as_of: str) -> tuple[str, list[float]]:
    alerts = [f for f in facts if f.severity == "alert"]
    watch = [f for f in facts if f.severity == "watch"]
    counts = [float(len(alerts)), float(len(watch))]
    head = f"{company.name} as of {as_of}: {len(alerts)} alert(s) and {len(watch)} item(s) to watch."
    if alerts:
        head += " Most urgent — " + alerts[0].statement
    elif watch:
        head += " Worth watching — " + watch[0].statement
    else:
        head += " No metric breaches its target or moves sharply."
    return head, counts


def _llm_prompt(company: CompanyProfile, facts: list[Fact], as_of: str) -> str:
    lines = "\n".join(f"[{f.id}] ({f.severity}) {f.statement}" for f in facts)
    goals = "; ".join(company.goals) or "none stated"
    return (
        f"You are the COO and chief strategy officer of {company.name} ({company.industry}). "
        f"Company goals: {goals}.\n"
        f"Below are verified facts computed from company data as of {as_of}.\n\n{lines}\n\n"
        "Write an executive summary of 120-180 words for the CEO: what matters most, "
        "why, and the two or three actions you recommend.\n"
        "STRICT RULES: use ONLY numbers that appear in the facts above, copied exactly; "
        "do not compute new numbers, percentages or totals; do not add facts about the "
        "company that are not listed. Cite the fact id in square brackets after each claim."
    )


class OllamaClient:
    """Local, free, open-source LLM via Ollama (https://ollama.com). No API key."""

    def __init__(self, model: str = "llama3.1", host: str = "http://localhost:11434", timeout: int = 120):
        self.model, self.host, self.timeout = model, host.rstrip("/"), timeout

    def __call__(self, prompt: str) -> str:
        body = json.dumps({"model": self.model, "prompt": prompt, "stream": False,
                           "options": {"temperature": 0.2}}).encode()
        req = urllib.request.Request(f"{self.host}/api/generate", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - local host by design
            return json.loads(resp.read())["response"].strip()


def collect_facts(p: Prepared, company: CompanyProfile, scenarios: list[tuple[str, float]] | None = None) -> tuple[list[Fact], list[tuple[str, str]], list[dict]]:
    """Run every analysis; one that cannot run is recorded, never faked."""
    facts: list[Fact] = []
    skipped: list[tuple[str, str]] = []
    forecast_rows: list[dict] = []

    def attempt(name: str, fn: Callable[[], list[Fact]]) -> None:
        try:
            facts.extend(fn())
        except NotComputable as exc:
            skipped.append((name, str(exc)))

    attempt("KPI snapshot", lambda: coo.kpi_snapshot(p, company))
    attempt("Anomaly detection", lambda: coo.detect_anomalies(p))
    try:
        f, table = coo.forecast_revenue(p)
        facts.extend(f)
        forecast_rows = table.to_dict("records")
    except NotComputable as exc:
        skipped.append(("Revenue forecast", str(exc)))
    attempt("Customer segmentation", lambda: cso.rfm_segments(p)[0])
    attempt("Revenue concentration", lambda: cso.abc_analysis(p))
    attempt("Growth-margin matrix", lambda: cso.growth_margin_matrix(p))

    if scenarios is None and "category" in p.available:
        top = p.frame.groupby("category")["revenue"].sum().sort_values(ascending=False)
        scenarios = [(str(top.index[0]), -10.0)] if len(top) else []
    for category, change in scenarios or []:
        attempt(f"Price scenario: {category} {change:+g}%", lambda c=category, ch=change: [cso.simulate_price_change(p, c, ch)])
    return facts, skipped, forecast_rows


def build_brief(
    df: pd.DataFrame,
    company: CompanyProfile = DEMO_COMPANY,
    colmap: ColumnMap | None = None,
    llm: LLM | None = None,
    scenarios: list[tuple[str, float]] | None = None,
) -> Brief:
    p = prepare(df, colmap)
    as_of = str(p.frame["order_date"].max().date())
    facts, skipped, forecast = collect_facts(p, company, scenarios)
    facts.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.domain, f.id))

    summary, counts = _template_summary(company, facts, as_of)
    source, report, rejected = "template", None, None

    if llm is not None:
        try:
            draft = llm(_llm_prompt(company, facts, as_of))
            report = verify(draft, facts, extra_allowed=counts, require_citations=True)
            if report.ok and draft.strip():
                summary, source = draft.strip(), "llm"
            else:
                parts = []
                if report.ungrounded:
                    parts.append(f"{len(report.ungrounded)} figure(s) not in the computed facts: {report.ungrounded[:6]}")
                if report.misattributed:
                    parts.append(f"{len(report.misattributed)} sentence(s) use figures from a fact they do not cite")
                if report.uncited:
                    parts.append(f"{len(report.uncited)} sentence(s) with figures but no citation")
                rejected = "; ".join(parts) or "empty response"
        except Exception as exc:  # noqa: BLE001 - model offline or malformed: fall back, say why
            rejected = f"LLM unavailable ({type(exc).__name__}); used the template summary"

    notes = [f"{n:,} row(s) dropped: {why}" for why, n in p.dropped.items()]
    return Brief(company.name, as_of, summary, source, facts, skipped, forecast, report, rejected, notes)
