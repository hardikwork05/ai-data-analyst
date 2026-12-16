# AI Data Analyst

Most people who own a spreadsheet cannot query it. They can open it, sort it, and
guess — but the question they actually have ("which region is carrying us, and by
how much?") needs a pivot table they will not build.

This answers that question in English, and then shows its working.

![Ask](docs/screenshots/ask.png)

**The rule the design exists to enforce: a number shown to you is always computed
by pandas, never written by a language model.**

A question picks an *operation*, expressed as a validated `QueryPlan`. The plan is
checked against the dataset's real columns and then executed. By the time any
prose is written, the numbers already exist — so the sentence can only restate
what was computed. Every answer carries the operation that produced it, so you
can re-run the arithmetic yourself rather than trusting it.

A question it cannot answer returns a reason, not a guess.

![Profile](docs/screenshots/profile.png)

## Run it

No database, no API key, no cloud account.

```bash
# API
cd backend
python -m venv .venv && .venv/Scripts/activate
pip install fastapi "uvicorn[standard]" pydantic pydantic-settings python-dotenv \
            python-multipart orjson structlog pandas numpy pytest httpx
cp .env.example .env      # then set SECRET_KEY
uvicorn app.main:app --port 8030

# UI (second terminal)
cd frontend && npm install && npm run dev -- -p 3020
```

```bash
cd backend && pytest -q     # 27 tests
```

## What it does

1. **Read** a CSV, including the cp1252 ones Excel produces
2. **Profile** every column: kind, nulls, distinct count, range — all computed
3. **Warn** about what would make an answer misleading: duplicate rows, mostly-empty columns, constant columns
4. **Answer** a question in English, with the operation shown beside the result
5. **Refuse** questions it cannot ground, naming the reason

## How it is built

[ARCHITECTURE.md](ARCHITECTURE.md) walks the request path and the decisions
worth defending.

## Stack

FastAPI · pandas · Next.js 16 · React Three Fiber · TypeScript

## AI COO / CSO copilot

Built on the same rule, extended to operations and strategy: weekly brief, anomaly
detection, forecasting, customer segments, growth-margin matrix, price what-ifs, and a
check that AI-written text only contains computed numbers. See [docs/COPILOT.md](docs/COPILOT.md).

## Workplace (role-based workforce system)

Role dashboards, daily check-ins, tasks, chat, alerts and an admin console, with a daily data update
and readable alert rules. See [docs/WORKFORCE.md](docs/WORKFORCE.md). Run the server and open
`/api/v1/workforce/app`.
