# AI Data Analyst — how it works

A walkthrough in the order a request travels. If you are reading this before an
interview, the four headings below are the four things worth being able to explain.

---

## 1. The problem

A spreadsheet owner has a question their spreadsheet can answer and they cannot
extract. Existing "chat with your data" tools answer it by letting a language
model write the number, which fails in the worst possible way: confidently, and
undetectably.

## 2. The request path

```
Browser (Next.js)
  │  app/page.tsx           upload, ask, render
  ▼
app/main.py                 CORS, request id, structured logging
  ▼
app/api/v1/datasets.py      HTTP only: validate, call, shape
  │
  ├─ services/storage/datasets.py    the dataframe, in process
  ├─ services/profiling/profiler.py  column kinds, ranges, warnings
  └─ services/ai/query_plan.py       question → QueryPlan → pandas
```

## 3. The three decisions worth defending

### The model chooses the operation; pandas produces the number

`QueryPlan` is a dataclass: an aggregation, an optional metric column, an
optional grouping, a sort and a limit. A question becomes a plan;
`validate_plan` checks it against the dataset's real columns and types;
`execute_plan` runs it with pandas.

Nothing downstream writes a figure. The answer sentence is assembled from values
that already exist in the result. A model that hallucinates a column name fails
in `validate_plan` with a message the user can act on, rather than producing a
plausible number nobody can check.

Today the planner is keyword-driven, which means the whole product works with no
API key and at no per-question cost. Swapping in an LLM planner means replacing
one function — the validation and execution below it are unchanged, and are what
make the guarantee hold.

### Refusing is a feature

`plan_from_question` raises `PlanError` when a question cannot be grounded: no
numeric column to measure, a column that does not exist, an average over text.
The endpoint returns 422 with the reason. Guessing is the failure mode this
whole design exists to avoid, so guessing is never the fallback.

### The profile is evidence, not decoration

Before any answer, every column is classified and measured, and the dataset is
checked for the things that quietly make an answer wrong: duplicate rows that
double totals, columns that are mostly empty, columns holding a single value.
Those warnings appear above the answer rather than in a footnote.

## 4. Where to look first

| Question | File |
|---|---|
| How is a question turned into an operation? | `backend/app/services/ai/query_plan.py` |
| What stops a bad plan running? | `validate_plan` in the same file |
| How are column kinds decided? | `backend/app/services/profiling/profiler.py` |
| Where are the HTTP routes? | `backend/app/api/v1/datasets.py` |
| How is the result drawn? | `frontend/app/BarField.tsx` |

## Bugs found while building this

| Bug | Cause |
|---|---|
| Every date column typed as categorical | pandas 3.0 gives strings a dedicated `str` dtype, so a `dtype == object` check silently stopped matching. Pinned by `test_iso_date_strings_are_recognised_as_dates` |
| "average revenue" computed a sum | `revenue` — a column name — was in the aggregation-word map and matched before `average`. Only verbs and quantifiers belong there |
| "lowest revenue by region" was ambiguous | `lowest` acted as both an aggregation and a sort. Superlatives now order a ranking; only explicit words like `minimum` change the measurement |
| Answers said "leads" when sorted ascending | The sentence assumed a descending ranking |

## Known gaps

- Datasets live in memory for the life of the process. Deliberate: the analysis path is the interesting part, and a database round trip per question changes no answer. `services/storage/datasets.py` is the only module to replace.
- The planner handles one aggregation with one optional grouping. No joins, no time bucketing, no multi-step questions.
- No authentication. Anyone who can reach the API can read any loaded dataset.
