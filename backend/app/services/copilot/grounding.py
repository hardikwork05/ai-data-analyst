"""Checking that written prose only contains numbers the code computed.

This is the research contribution of the project. A language model asked to
summarise business results will sometimes invent a plausible figure. Instead of
hoping it does not, we check: every number in its text must match a number in
the facts, at the precision it was written. If any does not, the text is
rejected and the template (which only restates facts) is used instead.

The check is deliberately strict and deliberately cheap. It cannot tell whether
a sentence is *sensible* — only that no figure was made up. That limit is stated
in the report rather than hidden.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from .facts import Fact

_NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_CITATION = re.compile(r"\[[^\]]*\]")
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s")


def extract_numbers(text: str) -> list[tuple[float, int]]:
    """Every figure in the text as (value, decimal places written)."""
    cleaned = _CITATION.sub(" ", text)
    cleaned = _DATE.sub(" ", cleaned)
    cleaned = _LIST_MARKER.sub("", cleaned)
    found = []
    for match in _NUMBER.findall(cleaned):
        raw = match.replace(",", "").lstrip("+")
        if raw in ("", "-"):
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        found.append((float(raw), decimals))
    return found


def _allowed(facts: Iterable[Fact], extra: Iterable[float]) -> set[float]:
    allowed: set[float] = set(float(x) for x in extra)
    for fact in facts:
        for value, _ in extract_numbers(fact.statement):
            allowed.add(value)
            allowed.add(abs(value))
        for v in fact.evidence.values():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                allowed.add(float(v))
                allowed.add(abs(float(v)))
    return allowed


def _matches(value: float, decimals: int, allowed: set[float]) -> bool:
    # A figure is grounded if it equals a computed value, or a computed value
    # rounded to the precision it was written at ("22.8" for 22.77).
    for a in allowed:
        if abs(a - value) < 1e-9 or round(a, decimals) == round(value, decimals) and abs(a - value) <= 0.5 * 10 ** (-decimals) + 1e-9:
            return True
    return False


@dataclass
class GroundingReport:
    ok: bool
    checked: int
    ungrounded: list[float] = field(default_factory=list)
    #: Sentences whose numbers are real but not from the fact they cite.
    misattributed: list[str] = field(default_factory=list)
    #: Sentences with figures and no citation (strict mode only).
    uncited: list[str] = field(default_factory=list)


_CITE_ID = re.compile(r"\[([^\]]+)\]")


def _sentences(text: str) -> list[str]:
    # "claim. [id]" -> "claim [id]." so a citation stays with its sentence.
    text = re.sub(r"([.!?])\s+(\[[^\]]+\])", r"\2\1", text)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def verify(
    text: str,
    facts: Iterable[Fact],
    extra_allowed: Iterable[float] = (),
    require_citations: bool = False,
) -> GroundingReport:
    """Check the figures in `text` against the facts.

    Loose mode (default): every figure must exist somewhere in the facts. This
    catches inventions but not a *true figure attached to the wrong claim*.

    Strict mode (`require_citations=True`): each sentence containing figures must
    cite a fact id in [brackets], and its figures must come from the facts it
    cites. This closes that gap, at the price of requiring the writer to cite.
    """
    facts = list(facts)
    extra = list(extra_allowed)
    allowed = _allowed(facts, extra)
    numbers = extract_numbers(text)
    bad = [v for v, d in numbers if not _matches(v, d, allowed)]
    if not require_citations:
        return GroundingReport(ok=not bad, checked=len(numbers), ungrounded=bad)

    by_id = {f.id: f for f in facts}
    misattributed: list[str] = []
    uncited: list[str] = []
    for sentence in _sentences(text):
        figures = extract_numbers(sentence)
        if not figures:
            continue
        cited = [by_id[i.strip()] for i in _CITE_ID.findall(sentence) if i.strip() in by_id]
        if not cited:
            uncited.append(sentence)
            continue
        local = _allowed(cited, extra)
        if any(not _matches(v, d, local) for v, d in figures):
            misattributed.append(sentence)
    ok = not bad and not misattributed and not uncited
    return GroundingReport(ok, len(numbers), bad, misattributed, uncited)
