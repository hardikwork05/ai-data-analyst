# AI Data Analyst — Agent Handoff Document

> **Purpose:** This document is the authoritative reference for any AI agent
> implementing tickets on this project. Read it entirely before writing a
> single line of code. It supersedes any general knowledge you have about
> "typical" project structures.

---

## 1. Project Overview

**AI Data Analyst** is a production-grade, multi-tenant SaaS platform where
organizations upload datasets and receive automated AI-powered analytics:
instant data profiling, interactive dashboards, natural-language Q&A grounded
in computed results, forecasting, anomaly detection, and structured PDF
business reports.

- **Type:** Full-stack SaaS web application
- **Cost to run:** Completely free in development (no paid services required)
- **Portfolio goal:** Demonstrates production architecture, not a demo project
- **Primary language:** Python (backend) + TypeScript (frontend)
- **AI behaviour:** The AI must behave like an experienced data analyst.
  It never fabricates statistics. Every answer is grounded in computed results.

---

## 2. Tech Stack

### Backend (this repository: `backend/`)

| Concern | Library / Tool | Notes |
|---|---|---|
| Framework | FastAPI | Async, auto OpenAPI docs |
| Language | Python 3.12 | Pinned via `.python-version` |
| Package manager | uv | `pyproject.toml` + `uv.lock` |
| ORM | SQLAlchemy 2.0 async | Mapped columns, async engine |
| Migrations | Alembic | In `migrations/` |
| Validation | Pydantic v2 | Request/response schemas |
| Settings | pydantic-settings | `app/core/settings.py` |
| Auth | python-jose + passlib | JWT + bcrypt (Phase 2) |
| Background jobs | FastAPI BackgroundTasks | Celery-ready interface |
| Data processing | Pandas + NumPy | Phase 3+ |
| ML / Forecasting | Scikit-learn | Phase 9 |
| Chart images | Plotly + Kaleido | Phase 8 report generation |
| Reports | Jinja2 + WeasyPrint | HTML-to-PDF, no paid APIs |
| AI provider | Google Gemini SDK | Default; abstracted behind BaseLLMProvider |
| JSON | orjson | Default FastAPI response class |
| Logging | structlog | Dev: console, Prod: JSON |
| Testing | pytest + pytest-asyncio + httpx | Async test support |
| Linting | Ruff | Replaces flake8 + isort |
| Formatting | Black | Line length 88 |
| Git hooks | pre-commit | Ruff + Black + file hygiene |

### Frontend (`frontend/`) — T-002 complete

| Concern | Library / Tool |
|---|---|
| Framework | Next.js 15 (App Router) |
| Language | TypeScript |
| Styling | Tailwind CSS |
| Components | shadcn/ui |
| Server state | TanStack Query v5 |
| Forms | React Hook Form + Zod |
| Charts | Plotly.js (react-plotly.js) |
| Auth | Auth.js v5 (NextAuth) |
| Dashboard layout | react-grid-layout |
| HTTP client | Axios |

### Infrastructure

| Concern | Tool | Notes |
|---|---|---|
| Database | PostgreSQL 16 | Via Docker Compose (T-003) |
| Local storage | Filesystem | `LocalStorageProvider` (T-010) |
| Dev orchestration | Docker Compose | PostgreSQL only for MVP |
| Frontend deploy | Vercel (free tier) | |
| Backend deploy | Railway / Render (free tier) | |

---

## 3. Folder Structure

```
backend/                          ← all Python source lives here
├── app/
│   ├── __init__.py
│   ├── main.py                   ← FastAPI app factory (create_app)
│   ├── api/
│   │   ├── __init__.py
│   │   └── v1/
│   │       ├── __init__.py
│   │       └── router.py         ← mounts sub-routers; no route logic here
│   ├── core/
│   │   ├── __init__.py
│   │   ├── settings.py           ← Pydantic Settings singleton (settings)
│   │   └── dependencies.py       ← shared FastAPI Depends() providers
│   ├── middleware/
│   │   ├── __init__.py           ← exports RequestIDMiddleware
│   │   └── request_id.py         ← UUID per-request tracing
│   ├── models/                   ← SQLAlchemy ORM models (T-005+)
│   │   └── __init__.py
│   ├── schemas/                  ← Pydantic request/response schemas
│   │   └── __init__.py
│   ├── services/                 ← all business logic lives here
│   │   ├── __init__.py
│   │   ├── ai/                   ← LLM provider abstraction + analyst
│   │   ├── dashboard/            ← dashboard generation
│   │   ├── forecasting/          ← forecasting + anomaly detection
│   │   ├── ingestion/            ← file connectors + pipeline
│   │   ├── profiling/            ← dataset profiler
│   │   ├── reports/              ← PDF report builder
│   │   └── storage/              ← StorageProvider abstraction
│   ├── background/
│   │   ├── __init__.py
│   │   └── tasks.py              ← plain async task functions (Celery-ready)
│   ├── db/
│   │   ├── __init__.py
│   │   ├── base.py               ← SQLAlchemy DeclarativeBase (T-003)
│   │   └── session.py            ← async engine + get_db() (T-003)
│   ├── utils/                    ← pure utility functions (no upward deps)
│   │   └── __init__.py
│   ├── constants/                ← enums and fixed values
│   │   └── __init__.py
│   └── exceptions/               ← typed AppException hierarchy
│       └── __init__.py
├── migrations/                   ← Alembic migration scripts (T-003)
├── templates/                    ← Jinja2 report templates (T-022)
├── tests/
│   ├── __init__.py
│   ├── conftest.py               ← app_instance + client fixtures
│   └── test_smoke.py             ← 11 smoke tests (all passing)
├── .editorconfig
├── .env                          ← local secrets (never committed)
├── .env.example                  ← documents every env variable
├── .gitignore
├── .pre-commit-config.yaml
├── .python-version               ← "3.12"
├── pyproject.toml                ← deps + ruff + black + pytest config
├── README.md
└── uv.lock                       ← committed; ensures reproducible installs
```

---

## 4. Architecture Decisions

These decisions are final for the current project phase. Do not change them
without an explicit user instruction and a new handoff document revision.

### 4.1 Clean Architecture layers

```
HTTP Request
  → Middleware (CORS, RequestID)
  → API Router (input validation only, no business logic)
  → Service Layer (all business logic)
  → Provider Abstraction (LLM, Storage, Connector)
  → Persistence (PostgreSQL / Filesystem)
  → Pydantic Response Schema
  → HTTP Response
```

Route handlers **must not** contain business logic. They validate input, call
the service, and return the response. Nothing else.

### 4.2 Multi-tenancy

- Row-level isolation using `organization_id` on every tenant-scoped table.
- A `TenantBase` SQLAlchemy mixin (T-005) provides the `organization_id`
  column and index on every model that inherits it.
- The `TenantContext` FastAPI dependency (T-008) extracts `organization_id`
  from the JWT on every request.
- A `get_or_404_for_tenant(model, id, tenant_ctx, db)` helper (T-008) enforces
  isolation on every ORM lookup. Cross-tenant access returns 404, not 403.
- The architecture abstracts tenant resolution so schema-per-tenant can be
  introduced for enterprise customers without business logic changes.

### 4.3 Provider abstractions

Every external dependency is behind an abstract interface:

| Abstract class | Default implementation | Future implementations |
|---|---|---|
| `BaseLLMProvider` | `GeminiProvider` | `OpenAIProvider`, `OllamaProvider`, `ClaudeProvider` |
| `StorageProvider` | `LocalStorageProvider` | `S3Provider`, `R2Provider` |
| `BaseConnector` | `CSVConnector`, `ExcelConnector`, `JSONConnector` | `PostgreSQLConnector`, `BigQueryConnector` |

Switching providers requires **only** a change to the `ENVIRONMENT` variable
(or the factory) — no business logic changes.

### 4.4 Background tasks (Celery-ready)

All task functions in `app/background/tasks.py` follow this contract:
- Plain `async` functions — no FastAPI `Depends()` injected
- Accept only primitive/serialisable arguments
- Create their own DB sessions from `AsyncSessionLocal`
- Handle their own exceptions; update resource status to `failed`

This means the same functions work with `FastAPI BackgroundTasks` today and
`Celery` in a future phase — no code changes to the task logic.

### 4.5 AI safety constraint

The LLM **never** executes arbitrary Python code. The chat system works as:
1. User sends a natural-language question.
2. `DataAnalystService` sends schema + profile summary (not raw data rows)
   to the LLM and instructs it to return a structured `OperationSpec` JSON.
3. `OperationExecutor` translates the spec into safe Pandas operations.
4. Results are grounded in computed values, not LLM hallucination.

### 4.6 Structured logging

`structlog` is configured in `app/main.py` at module load time.

- `ENVIRONMENT=development` → `ConsoleRenderer` (coloured, human-readable)
- `ENVIRONMENT=production` → `JSONRenderer` (machine-readable JSON lines)

Log level is set from `settings.LOG_LEVEL` via `logging.getLevelName()`.
Use `structlog.get_logger()` in every module. Log events as snake_case strings
with keyword arguments, not interpolated strings:

```python
# Correct
logger.info("dataset_uploaded", dataset_id=str(dataset.id), rows=row_count)

# Wrong
logger.info(f"Dataset {dataset.id} uploaded with {row_count} rows")
```

### 4.7 Settings and configuration

All configuration lives in `app/core/settings.py` as a Pydantic `Settings`
class. Import the module-level singleton:

```python
from app.core.settings import settings
```

- Never use `os.environ.get()` directly anywhere in the application.
- Never hardcode strings that belong in configuration.
- `SECRET_KEY` is the only required field with no default. The app will not
  start if it is absent. All other fields have safe defaults.
- Fields typed as `Literal[...]` are validated at startup against an allowlist.

### 4.8 Response class

`ORJSONResponse` is the default response class for all FastAPI endpoints.
It handles `UUID`, `datetime`, and `Decimal` without custom encoders.
Do not switch individual endpoints back to `JSONResponse`.

### 4.9 Error handling

The global exception handler in `app.main._register_exception_handlers`
catches all unhandled exceptions and returns:

```json
{
  "error": "InternalServerError",
  "message": "An unexpected error occurred. Please try again later.",
  "request_id": "<uuid>"
}
```

Stack traces are **never** returned to API consumers. They are logged via
`structlog` with the `request_id` attached for correlation.

Domain-specific exceptions will be typed `AppException` subclasses
(defined in `app/exceptions/`) mapped to HTTP status codes by the global
handler — keeping HTTP concerns out of the service layer.

---

## 5. Completed Tickets

### T-001 — Backend Project Initialization ✅ COMPLETE (+ Refinement Pass)

**What was built:**

The complete production-grade backend foundation. Every subsequent ticket
builds on this without modifying the scaffolding.

**Files created:**

| File | Purpose |
|---|---|
| `app/main.py` | FastAPI factory, CORS + RequestID middleware, lifespan, exception handler |
| `app/core/settings.py` | Pydantic Settings with Literal types + all env vars documented |
| `app/core/dependencies.py` | Stub — `get_db`, `get_current_user`, `get_tenant_context` ready for T-003/T-006/T-008 |
| `app/middleware/__init__.py` | Exports `RequestIDMiddleware` |
| `app/middleware/request_id.py` | UUID4 per-request tracing middleware |
| `app/api/v1/router.py` | Empty `api_v1_router = APIRouter()` — sub-routers added by future tickets |
| `app/db/base.py` | Stub — DeclarativeBase scaffold for T-003 |
| `app/db/session.py` | Stub — async engine scaffold for T-003 |
| `app/background/tasks.py` | Stub — Celery-ready task interface documented |
| `app/utils/__init__.py` | Empty utilities package |
| `app/constants/__init__.py` | Empty constants/enums package |
| `app/exceptions/__init__.py` | AppException hierarchy scaffold |
| `tests/conftest.py` | `app_instance` + `client` session-scoped fixtures |
| `tests/test_smoke.py` | 11 smoke tests across 3 classes (all passing) |
| `pyproject.toml` | Full project config: deps, Ruff, Black, pytest |
| `.env.example` | Documents every env variable with descriptions |
| `.editorconfig` | Cross-editor formatting rules |
| `.gitignore` | Python / uv / IDE ignores |
| `.pre-commit-config.yaml` | Ruff + Black + pre-commit-hooks |

**Key design decisions made in T-001:**

- `create_app()` factory pattern — not bare module-level `FastAPI()`
- `structlog` replaces `logging.basicConfig` — structured from day one
- `ORJSONResponse` as default response class — handles UUID/datetime
- `RequestIDMiddleware` in its own package — `app/middleware/`
- `settings.API_V1_PREFIX` used in router mount — no hardcoded strings
- `uv` + `pyproject.toml` — no `requirements.txt`, no Poetry
- `uv.lock` committed to source control

**Test results at completion:**

```
11 passed in 0.44s
Platform: win32 — Python 3.12.12
```

**Runtime dependencies installed (11 total):**

```
fastapi, uvicorn[standard], pydantic, pydantic-settings, python-dotenv,
sqlalchemy[asyncio], alembic, asyncpg, python-multipart, orjson, structlog
```

### T-002 — Frontend Project Initialization ✅ COMPLETE

**What was built:**

The complete Next.js 15 frontend foundation. All tooling, dependencies, folder
structure, and providers are in place. Every subsequent frontend ticket builds
on this without modifying the scaffolding.

**Files created:**

| File | Purpose |
|---|---|
| `app/layout.tsx` | Server Component root layout — metadata, fonts, imports Providers |
| `app/providers.tsx` | Client Component — QueryClientProvider (SessionProvider added T-009) |
| `app/page.tsx` | Placeholder homepage — replaced in T-009 with auth redirect |
| `app/globals.css` | Tailwind v4 + shadcn/ui CSS variables + theme tokens |
| `app/(auth)/.gitkeep` | Placeholder for auth route group (T-009) |
| `app/(protected)/.gitkeep` | Placeholder for protected route group (T-009) |
| `app/api/.gitkeep` | Placeholder for Next.js API routes (T-009) |
| `lib/api/client.ts` | Bare Axios instance — baseURL from NEXT_PUBLIC_API_URL, auth header stub |
| `lib/types/index.ts` | Shared TypeScript types — mirrors backend Pydantic schemas |
| `lib/utils.ts` | shadcn/ui `cn()` helper (clsx + tailwind-merge) |
| `components/ui/` | 12 shadcn/ui components: button, card, input, form, label, badge, skeleton, toast, dialog, dropdown-menu, separator, table |
| `components/charts/.gitkeep` | Placeholder for Plotly chart wrappers |
| `components/dashboard/.gitkeep` | Placeholder for dashboard components |
| `components/chat/.gitkeep` | Placeholder for chat interface components |
| `components/datasets/.gitkeep` | Placeholder for dataset components |
| `components/reports/.gitkeep` | Placeholder for report components |
| `.env.local` | Local dev env — NEXT_PUBLIC_API_URL=http://localhost:8000 |
| `.env.local.example` | Documents all frontend env vars |
| `.prettierrc` | Prettier config — 100 char width, double quotes, LF line endings |
| `.prettierignore` | Ignores .next/, node_modules/, public/ |
| `components.json` | shadcn/ui config — base-nova style, neutral color, CSS variables |
| `tsconfig.json` | strict: true, @/* → ./* path alias |
| `package.json` | All dependencies including TanStack Query v5, Axios, shadcn, next-auth beta |

**Key design decisions made in T-002:**

- `app/layout.tsx` is a **Server Component** — preserves `metadata` export
- `app/providers.tsx` is a **Client Component** — holds all client-boundary providers
- This split is the correct Next.js App Router pattern for mixing metadata with client state
- `QueryClient` initialised with `useState(() => new QueryClient())` — one instance per session
- `lib/api/client.ts` is intentionally bare — auth interceptor added in T-009
- shadcn/ui `base-nova` style selected (latest shadcn v4 default) with neutral base color
- `NEXT_PUBLIC_API_URL` is the only env var needed at T-002 stage
- `next-auth@beta` (v5.0.0-beta.32) installed — configured in T-009
- `@base-ui/react` added by shadcn CLI as a peer dep for base-nova components

**Additional fix applied in T-002:**

All 28 backend Python files had UTF-8 BOM bytes prepended (caused by Windows
PowerShell 5 `Set-Content -Encoding UTF8` during T-001 writes). BOM stripped
from all files. `pyproject.toml` BOM was causing `hatchling` TOML parse failures.

**Build result:**

```
▲ Next.js 16.2.12 (Turbopack)
✓ Compiled successfully in 3.2s
✓ Finished TypeScript in 3.0s
✓ Generating static pages (4/4)
Exit code: 0
```

**Dev server result:**

```
HTTP 200 at localhost:3000 — 13261 bytes served
```

**Backend test result (post BOM fix):**

```
11 passed, 1 warning in 0.05s
Platform: win32 — Python 3.12.12
```

---

## 6. Current Ticket

### T-003 — Docker Compose & Database Setup

**Status:** NOT STARTED — this is the next ticket to implement.

**Objective:**

Configure the local development environment with Docker Compose running
PostgreSQL 16. Connect the backend to the database via SQLAlchemy async
engine and verify the connection on startup.

**Scope:**

- Create `docker-compose.yml` at project root: PostgreSQL 16 service with
  named volume, health check, env vars
- Implement `app/db/base.py` — `Base = DeclarativeBase()`
- Implement `app/db/session.py` — async engine, `AsyncSessionLocal`, `get_db()`
- Add database startup verification to FastAPI lifespan
- Create first real Alembic migration: empty baseline
- Verify `alembic upgrade head` and `alembic downgrade base` both work

**Dependencies:** T-001 (backend), T-002 (frontend, for full stack context)

---

**Objective:**

Initialize the Next.js 15 frontend project with TypeScript, Tailwind CSS,
shadcn/ui, Auth.js, TanStack Query, and all required dependencies. Establish
the complete folder structure and tooling baseline. The frontend must
communicate with the backend API (running on `localhost:8000`) through an
authenticated Axios client.

**Scope:**

- Bootstrap with `create-next-app@latest` (TypeScript, Tailwind, App Router)
- Install all frontend dependencies listed in Section 2
- Initialize shadcn/ui and add core components
- Create the complete folder structure: `app/(auth)/`, `app/(protected)/`,
  `components/`, `lib/api/`, `lib/types/`
- Create `lib/api/client.ts` as a bare Axios instance (auth headers added in T-009)
- Configure path aliases in `tsconfig.json`: `@/` maps to project root
- Configure ESLint and Prettier
- Create a placeholder homepage at `app/page.tsx`
- `npm run build` must complete without errors

**What this ticket does NOT include:**

- Authentication pages (T-009)
- Protected routes or middleware (T-009)
- Any API calls to the backend
- Any components beyond placeholder pages

**Definition of Done:**

- `npm run dev` serves placeholder homepage at `localhost:3000`
- `npm run build` completes with zero TypeScript or lint errors
- All tooling (ESLint, Prettier, shadcn) configured and passing
- Folder structure matches the SDD Section 5 exactly

**Dependencies:** T-001 (backend must exist; frontend calls its API)

---

## 7. Coding Standards

These standards apply to every line of code written on this project.
They are not suggestions. Do not deviate from them.

### 7.1 Python (backend)

**Imports**
- `from __future__ import annotations` at the top of every module
- Standard library → third-party → first-party (enforced by Ruff `isort`)
- Absolute imports only — no relative imports (e.g. `from app.core.settings import settings`)

**Types**
- Type hints on every function parameter and return value — no exceptions
- Use `Literal[...]` for fields with a fixed set of allowed values
- Use `from collections.abc import ...` not `from typing import ...` for
  `Generator`, `AsyncGenerator`, `Callable`, `Sequence` (Python 3.12 standard)
- `Any` is forbidden unless genuinely unavoidable and commented

**Docstrings**
- Every public class and function must have a Google-style docstring
- Args, Returns, Raises sections required where applicable
- Module-level docstring required on every file

**Functions**
- Keep functions small and single-purpose
- Prefer composition over inheritance
- No business logic in route handlers — delegate to service layer immediately
- No `os.environ.get()` — always use `settings.<FIELD>`

**Logging**
- `import structlog; logger = structlog.get_logger()` in every module that logs
- Log with keyword arguments: `logger.info("event_name", key=value)`
- Never use f-strings in log calls

**Error handling**
- Services raise typed exceptions (`AppException` subclasses when implemented)
- Route handlers use FastAPI's `HTTPException` for HTTP-level errors only
- Background tasks catch all exceptions, log them, and update resource status

**Testing**
- Every new service function needs a corresponding unit test
- Use the `app_instance` and `client` fixtures from `conftest.py`
- Mock external services (LLM, storage) — no real API calls in tests
- Test file naming: `test_<module>.py`

### 7.2 TypeScript (frontend — when implemented)

- Strict TypeScript (`strict: true` in `tsconfig.json`)
- No `any` types — use `unknown` and narrow properly
- Interface names: `PascalCase` prefixed with `I` only for React props
- All API response types mirrored from backend Pydantic schemas
- TanStack Query hooks in `lib/api/<domain>.ts`, not in components
- Business logic in `lib/` hooks, not in React components
- shadcn/ui components preferred over custom implementations

---

## 8. Constraints

These constraints are hard limits. They exist for deliberate architectural
reasons. Do not work around them.

### 8.1 Zero cost

Every tool, service, and API used during development must be free.

- No paid LLM APIs without explicit user approval
- Gemini free tier is the default AI provider
- PostgreSQL runs locally via Docker Compose
- No Redis or Celery infrastructure until explicitly requested
- Frontend on Vercel free tier, backend on Railway/Render free tier

### 8.2 No unapproved dependencies

Do not add new dependencies to `pyproject.toml` or `package.json` without
asking the user first. The existing dependency list was chosen deliberately.

If a ticket seems to require a new library that is not already listed:
1. Stop and ask the user before adding it.
2. Prefer implementing with what is already available.
3. If the dependency is truly necessary, propose it with a justification.

### 8.3 No architecture changes

The architecture in this document is final for the current project phase.
Do not:
- Change the module structure
- Move business logic into route handlers
- Bypass the provider abstraction pattern
- Remove `from __future__ import annotations` from any file
- Switch the default response class away from `ORJSONResponse`
- Use `logging.basicConfig` or `print()` — use `structlog` only
- Use `os.environ.get()` — use `settings` only
- Hardcode strings that belong in configuration

### 8.4 No scope creep

Implement only what the current ticket specifies.

- Do not implement future ticket functionality early
- Do not add "nice to have" features that are not in the ticket
- Do not refactor code from other tickets unless that refactoring is
  explicitly listed as part of the current ticket
- Do not add extra test cases beyond what the ticket requires
  (but do not remove required tests either)

### 8.5 Tenant isolation is non-negotiable

Every database query on a tenant-scoped model must include
`organization_id` filtering. Use `get_or_404_for_tenant()` (T-008) for all
single-resource lookups. A test for cross-tenant isolation must accompany
every new resource endpoint.

### 8.6 AI safety

- The LLM must never receive raw dataset rows
- The LLM must never produce or execute arbitrary Python code
- Only schema, profile summaries, and computed aggregates go to the LLM
- `OperationExecutor` is the only entry point for LLM-driven data operations

### 8.7 Background task interface

All background task functions in `app/background/tasks.py` must follow the
Celery-compatible interface defined in that module's docstring. Do not inject
FastAPI dependencies into task functions.

---

## 9. SDD Reference

The full Software Design Document is the source of truth for all architectural
decisions. It contains:

- Functional and non-functional requirements
- Complete database schema (ER diagram)
- API design philosophy
- All workflow diagrams (auth, upload, dashboard, chat, reports)
- Security and logging strategy
- Testing and deployment strategy

The SDD was defined in the planning session that preceded this implementation.
Key SDD sections relevant to upcoming tickets:

| SDD Section | Relevant to |
|---|---|
| Section 6 — Authentication Flow | T-002, T-005, T-006, T-007, T-008, T-009 |
| Section 8 — Database Model Overview | T-003, T-005 |
| Section 12 — File Upload Workflow | T-010, T-011, T-012, T-013, T-014, T-015 |
| Section 11 — AI Workflow | T-016, T-017, T-018 |
| Section 13 — Dashboard Workflow | T-019, T-020, T-021 |
| Section 14 — Chat Workflow | T-022, T-023 |
| Section 15 — Report Generation Workflow | T-024, T-025 |

---

## 10. Rules for the Implementing Agent

Read these before starting any ticket. They apply without exception.

1. **Read before writing.** Always read the relevant existing files before
   modifying or extending them. Never assume what a file contains.

2. **One ticket at a time.** Implement only the current ticket. Stop when
   it is complete. Do not begin the next ticket.

3. **Run verification after every ticket.** Before declaring a ticket done,
   run `uv run pytest` and confirm all tests pass. Fix failures before
   declaring completion.

4. **Preserve all existing tests.** Never delete, skip, or modify existing
   tests to make them pass. If a refactor breaks an existing test, the
   refactor is wrong.

5. **No new dependencies without approval.** See constraint 8.2.

6. **Follow the folder structure exactly.** New files go in the locations
   defined in Section 3 and the SDD. Do not create new top-level directories.

7. **Update this document.** When a ticket is completed, update Section 5
   (Completed Tickets) and Section 6 (Current Ticket) accordingly.

8. **Match the existing code style.** Before writing new code, read adjacent
   existing files to understand the docstring format, import order, and
   naming conventions in use. Match them exactly.

9. **No silent failures.** Background tasks must log errors and update
   resource status to `failed`. They must never silently swallow exceptions.

10. **Settings over hardcoding.** Every configurable value goes in
    `app/core/settings.py` and is documented in `.env.example`.

11. **Structlog everywhere.** Every module that produces log output must use
    `structlog.get_logger()`. No `print()`, no `logging.getLogger()`.

12. **If something is unclear, ask.** Do not guess at intended behaviour.
    Ask the user before implementing anything you are uncertain about.

---

*Last updated: T-002 complete — Frontend Project Initialization*
*Next action: Implement T-003 — Docker Compose & Database Setup*
