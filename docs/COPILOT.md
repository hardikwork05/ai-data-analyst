# AI COO / CSO Copilot

A decision-support copilot for a small or mid-sized business. It reads the
company's order data and produces a weekly brief the way a COO (what is running
badly *now*?) and a CSO (where should we put effort?) would — with every figure
computed by code and checked, never written freely by a language model.

**Research question.** Does grounding an LLM's business recommendations in
computed analytics improve the accuracy and trustworthiness of operational and
strategic decision support, compared with an ungrounded LLM?

## Run it

```bash
cd backend
pip install -e . scikit-learn statsmodels pandas numpy pytest httpx
SECRET_KEY=any-long-random-string pytest -q                 # 64 tests
python -m evaluation.anomaly_benchmark                      # the measured results table
```

API (`uvicorn app.main:app --port 8030`):

| Call | What it does |
|---|---|
| `POST /api/v1/copilot/demo` | Load the synthetic demo company; returns `dataset_id` and the planted problems |
| `POST /api/v1/copilot/{dataset_id}/brief` | Build the weekly brief. Body is optional: `company`, `column_map`, `scenarios`, `use_llm` |

Using her real data: upload the CSV, then pass `column_map`, e.g.
`{"order_date": "Date of sale", "region": "Zone", "revenue": "Net sales"}`.
Only `order_date` and `revenue` (or `quantity` + `unit_price`) are required.
Anything that cannot be computed because a column is missing is listed under
**Could not assess** in the brief — never guessed.

## Live dashboard

Real-time view of the whole pipeline: orders arrive one simulated day per tick, and
every number, alert and chart is recomputed from the data released so far.

```bash
cd backend && SECRET_KEY=any-long-random-string uvicorn app.main:app --port 8030
# open  http://localhost:8030/api/v1/copilot/live/dashboard
```

What you can do in it: edit company targets (verdicts change instantly), inject an
incident (return spike, delivery delay, demand drop) and watch how fast it is caught,
run price what-ifs, and test sentences against the grounding gate. The activity log
records every alert raised or cleared and every edit.

`python -m evaluation.record_live` records a run of the same engine and writes
`docs/live-demo/` — the same page, replaying the recording, for sharing without a server.
Early-warning drift (`coo.detect_drift`) caught the planted West return spike on its
third day; the weekly scan could not have spoken before the week ended.

## How it works — the ideas to teach, in order

| # | Idea | Plain-language version | Code |
|---|---|---|---|
| 1 | **Fact** | A sentence plus the numbers and method behind it. The unit of truth. | `facts.py` |
| 2 | **Company profile** | Targets turn a number into a verdict: 31% margin is fine or alarming depending on the goal. | `company.py` |
| 3 | **Column map** | Her export's column names differ from ours; map them once. | `schema.py` |
| 4 | **KPI snapshot** | Last 28 days vs the 28 before, vs targets. Percentage metrics change in *points*, not percent. | `coo.py` |
| 5 | **Anomaly detection** | Remove the normal level (rolling median), then flag weeks far outside normal wobble (robust z-score). Must also be large in business terms. | `coo.py` |
| 6 | **Forecast + backtest** | A forecast is only trusted if the same method would have beaten a naive guess on weeks it hadn't seen. | `coo.py` |
| 7 | **RFM segmentation** | Rank customers by how recently, how often, how much they buy; cluster into tiers. | `cso.py` |
| 8 | **Pareto / ABC** | A few products usually carry most of the revenue. | `cso.py` |
| 9 | **Growth-margin matrix** | Stars, cash cows, question marks, dogs — measured, not guessed. | `cso.py` |
| 10 | **Price elasticity + what-if** | If we cut a price 10%, revenue may rise while *profit falls*. Refuses when the data cannot support an estimate. | `cso.py` |
| 11 | **Grounding check** | Every number in AI-written text must match a computed fact; in strict mode, the fact it *cites*. | `grounding.py` |
| 12 | **Brief** | Ties it together; optional local LLM (Ollama) whose output is verified or discarded. | `brief.py` |

## What we measured

**Anomaly detection** vs problems planted on known dates (8 random companies):

| z threshold | Precision | Recall | Alerts per company |
|---|---|---|---|
| 3.5 (sensitive) | 0.44 | 0.98 | 13.9 |
| 5.0 (balanced) | 0.87 | 0.77 | 5.4 |
| 7.0 (strict) | 1.00 | 0.65 | 3.9 |

No setting is both fully sensitive and fully precise; the threshold is a
management choice about the cost of a missed problem vs a false alarm.

**Price elasticity** recovered the planted truth inside its 95% interval for
Electronics (−1.43 [−2.04, −0.81] vs true −1.8). It refused Home and Grocery
because the effect was not statistically reliable — correct behaviour, not a bug.

**Grounding.** Four test cases are locked in: faithful, invented figure, true
figure attached to the wrong claim, and uncited figure. Loose checking (does the
number exist anywhere?) misses the third; strict checking (does it match the fact
cited?) catches it.

## Bugs found and fixed while building (worth telling the story of)

| Bug | Cause | Pinned by |
|---|---|---|
| Last complete week silently dropped from every weekly series | "Drop the trailing partial week" ran after the minimum-rows filter had already removed it, so it dropped the last *full* week instead | `test_weekly_series_keeps_the_last_complete_week` |
| Revenue anomalies were mostly noise | One $899 sale swings a region's weekly revenue by 50%; demand is now tracked as order volume | benchmark |
| Elasticity estimates had the wrong sign | Price was measured as revenue ÷ units, which mostly tracks *product mix*. Now a discount-depth price index | `test_elasticity_confidence_interval_covers_the_planted_truth` |
| Elasticity understated by half | A straight-line time trend cannot absorb a compounding trend plus a holiday surge; now a flexible spline baseline | same |
| Falling category told to "harvest the cash" | Advice text ignored a −30% trend | `test_matrix_identifies_the_planted_decline_in_home` |
| Grounding passed a real number on the wrong claim | Loose check only tested that the number existed somewhere | `test_true_figure_attached_to_wrong_claim_is_caught_only_in_strict_mode` |

## Honest limits (these belong in the report's Limitations chapter)

- The demo company is **synthetic**. It is what lets us score against known truth,
  but real data is messier; a real-company run is a separate, weaker kind of evidence.
- Grounding proves no figure was *invented* or *misattributed*. It cannot prove a
  sentence is *sensible* or that the advice is *good*. That needs human judgement
  (her External Project Guide scoring the recommendations).
- Elasticity assumes costs and competitors do not react to a price change.
- The LLM path (`OllamaClient`) is implemented and tested with stand-in models,
  but has **not yet been run against a real local model**. The grounded-vs-
  ungrounded benchmark is the next step and needs Ollama on a machine with a GPU
  or enough RAM.

## Next

1. Brief page in the web UI.
2. LLM benchmark: ~40 questions with known answers; ungrounded LLM vs grounded
   copilot vs manual Excel baseline; measure numeric accuracy and hallucination rate.
3. Map her real company's columns; run the brief on it (with permission, anonymised).
4. Proposal (Format-2) and report skeleton (Format-3).

*Generative-AI use must be declared on the report's declaration page.*
