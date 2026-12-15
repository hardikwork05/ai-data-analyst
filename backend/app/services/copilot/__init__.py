"""AI COO / CSO copilot.

One rule runs through every module here, inherited from `services/ai/query_plan.py`:

    Numbers are computed by code. Language is written afterwards.

Each analysis returns `Fact` objects. A Fact carries its statement, the evidence
behind it, and the method that produced it. Anything that later writes prose —
a template or a language model — can only restate facts, and `grounding.py`
checks that it did.
"""
