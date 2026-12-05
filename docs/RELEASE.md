# GoldAI Personal Release Runbook (Phase 10)

This is the personal, localhost-only release procedure for GoldAI v1.4.0. The
application is single-user and runs entirely on this Windows machine.

> **Safety:** GoldAI is demo-account only. Live-account trading stays disabled in
> code and configuration. Never point `MT5_TERMINAL_PATH` at a live account.

## 1. Prerequisites

- Windows with SQL Server reachable as `GoldAI_DB`.
- Python 3.12 virtual environment at `.venv` with `backend/requirements.txt`.
- Node.js + npm for building the frontend.
- MetaTrader 5 terminal installed (optional; only needed for live demo data).
- `.env` configured from `.env.example` (SQL Server + MT5 demo credentials).

Set the release version in `.env` (the value overrides the code default):

```powershell
APP_VERSION=1.4.0
```

## 2. Apply database migrations

```powershell
.\.venv\Scripts\alembic.exe -c migrations\alembic.ini upgrade head
```

## 3. Build and run the personal release

One command builds the frontend (if needed) and starts the API + UI together:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local.ps1
```

Then open <http://127.0.0.1:8000>. FastAPI serves the built React app and the
`/api/v1` endpoints from the same process.

Manual equivalent:

```powershell
Set-Location frontend
npm install
npm run build
Set-Location ..
.\.venv\Scripts\uvicorn.exe --app-dir backend app.main:app --host 127.0.0.1 --port 8000
```

## 4. Development mode (hot reload)

Run the backend and Vite separately:

```powershell
.\.venv\Scripts\uvicorn.exe --app-dir backend app.main:app --host 127.0.0.1 --port 8000 --reload
Set-Location frontend
npm run dev
```

When `frontend/dist` is absent the backend skips static serving, so the SPA is
loaded from Vite on port 5173.

## 5. Release verification checklist

```powershell
.\.venv\Scripts\pytest.exe -c backend\pyproject.toml tests -q
.\.venv\Scripts\ruff.exe check backend tests migrations ai trading
.\.venv\Scripts\pyright.exe
Set-Location frontend; npm run lint; npm test; npm run build
```

- [ ] All backend tests pass.
- [ ] Ruff and Pyright report no errors.
- [ ] Frontend lint, Vitest, and production build pass.
- [ ] `http://127.0.0.1:8000/api/v1/health` returns `status: ok`.
- [ ] The dashboard loads from `http://127.0.0.1:8000` (not just Vite).
- [ ] Emergency Stop is inactive and auto-trading stays OFF until manually enabled.

## 6. Backup and rollback

- Back up `GoldAI_DB` before upgrading (SQL Server Management Studio or `BACKUP DATABASE`).
- Keep the previous `frontend/dist` build; rebuild from a known-good git commit to roll back.
- Alembic downgrade is available for each migration, e.g.
  `.\.venv\Scripts\alembic.exe -c migrations\alembic.ini downgrade -1`.

## 7. What Phase 10 changed

- Route-level code splitting (`React.lazy` + `Suspense`) and vendor chunking to
  shrink the initial frontend bundle.
- GZip response compression in FastAPI.
- Single-process personal release: FastAPI serves the built SPA with
  client-side-routing fallback and a path-traversal guard.
- `scripts/run_local.ps1` launcher and this runbook.
