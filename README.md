# GoldAI v1.4

Personal AI-powered XAU/USD trading and market analysis platform for Windows localhost.

> **Current Status:** Phase 10 complete — v1.4.0 personal release (all phases approved).  
> **Execution Environment:** Demo Account Only (Live-account trading is permanently disabled).

## Implemented Project Structure

- `backend/` — FastAPI application, `.env`-driven configuration, structured logging, SQLAlchemy/pyodbc database session, and REST APIs (`/health`, `/market-data`, `/analysis`, `/training`, `/models`, `/backtests`, `/risk`, `/signals`, `/demo-trading`)
- `ai/` — Causal feature engineering (`features/`), triple-barrier labeling (`labeling/`), chronological/walk-forward training (`training/`), metrics (`evaluation/`), joblib bundle storage (`registry/`), and signal-only inference (`inference/`)
- `trading/` — Strategy abstractions (`strategies/`), isolated event-driven backtester (`backtesting/`), fail-closed 14-check risk engine (`risk/`), and demo-only MT5 execution adapter (`execution/`)
- `frontend/` — React + Vite + Tailwind CSS dark trading terminal (8 pages, Lightweight Charts, Recharts, Vitest)
- `migrations/` — Alembic migrations targeting `GoldAI_DB` (`0001` through `0008`)
- `tests/` — Pytest unit, data-quality, leakage, model, backtesting, and `GoldAI_DB` integration tests
- `storage/logs/` — Rotating application logs (`goldai.log`)
- `scripts/` — Personal-release launcher (`run_local.ps1`)
- `docs/` — Technical, database, API, QA, release, and progress documentation

## Local Setup (Windows)

### 1. Environment Configuration

Copy `.env.example` to `.env` and set your SQL Server settings:

```powershell
Copy-Item .env.example .env
```

### 2. Backend Setup

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
.\.venv\Scripts\alembic.exe -c migrations\alembic.ini upgrade head
.\.venv\Scripts\uvicorn.exe --app-dir backend app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Frontend Setup

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

## Personal Release (Phase 10)

Build the frontend once and run the UI + API from a single process:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local.ps1
```

Open `http://127.0.0.1:8000` in your browser. See `docs/RELEASE.md` for the full
release, backup, rollback, and verification runbook.

## Verification Commands

```powershell
.\.venv\Scripts\pytest.exe -c backend\pyproject.toml tests -v
.\.venv\Scripts\ruff.exe check backend tests migrations ai trading
.\.venv\Scripts\pyright.exe
Set-Location frontend; npm run lint; npm test; npm run build
```

