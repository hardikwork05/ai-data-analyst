"""The unit of truth: a computed statement with its evidence and method."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Severity = Literal["info", "watch", "alert"]
Domain = Literal["coo", "cso"]

SEVERITY_ORDER = {"alert": 0, "watch": 1, "info": 2}


class NotComputable(Exception):
    """An analysis was asked for that the data cannot support.

    Raised instead of guessing. The brief lists these under "could not assess",
    so a gap in the data is visible rather than silently papered over.
    """


@dataclass(frozen=True)
class Fact:
    id: str
    domain: Domain
    kind: str
    severity: Severity
    #: Written by code from the evidence — never by a language model.
    statement: str
    #: Every figure behind the statement, so the arithmetic can be re-run.
    evidence: dict[str, Any] = field(default_factory=dict)
    #: Plain-English description of exactly what was computed.
    method: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _native(asdict(self))


def _native(value: Any) -> Any:
    """numpy scalars -> plain Python, so facts serialise to JSON anywhere."""
    if isinstance(value, dict):
        return {k: _native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_native(v) for v in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        value = value.item()
    # NaN/Infinity are not valid JSON; browsers' JSON.parse rejects them.
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    return value
