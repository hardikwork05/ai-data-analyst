# AI Data Analyst — Backend

FastAPI backend for the AI Data Analyst SaaS platform.

## Requirements

- [uv](https://docs.astral.sh/uv/) ≥ 0.5
- Python 3.12 (managed automatically by uv)
- Docker (for PostgreSQL in T-003+)

## Quick Start

### 1. Install uv

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. Install dependencies

```bash
cd backend
uv sync
```

### 3. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 4. Run the development server

```bash
uv run uvicorn app.main:app --reload
```

The API will be available at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`

## Development

### Run tests

```bash
uv run pytest
```

### Run linter

```bash
uv run ruff check .
```

### Run formatter

```bash
uv run black .
```

### Run all pre-commit hooks

```bash
uv run pre-commit run --all-files
```

### Install pre-commit hooks (run once after cloning)

```bash
uv run pre-commit install
```

## Project Structure

```
backend/
├── app/
│   ├── main.py              # FastAPI app factory
│   ├── api/v1/              # Route handlers
│   ├── core/
│   │   └── settings.py      # Pydantic Settings (all config)
│   ├── models/              # SQLAlchemy ORM models
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Business logic (never in routes)
│   ├── background/          # Async task functions
│   └── db/                  # Engine, session, declarative base
├── migrations/              # Alembic migration scripts
├── templates/               # Jinja2 report templates
└── tests/                   # pytest test suite
```

## Implementation Status

| Ticket | Description | Status |
|--------|-------------|--------|
| T-001  | Project scaffolding | ✅ Complete |
| T-002  | Frontend initialization | ⬜ Pending |
| T-003  | Docker Compose & Database | ⬜ Pending |
| T-004  | Health check endpoint | ⬜ Pending |
| T-005+ | Authentication & beyond | ⬜ Pending |
