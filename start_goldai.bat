@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found: .venv\Scripts\python.exe
    echo Create it first, for example:  python -m venv .venv  ^&^&  .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

rem Check whether something is already listening on port 8000
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo GoldAI backend is already running on port 8000.
) else (
    echo Starting GoldAI backend on http://127.0.0.1:8000 ...
    start "GoldAI Backend" /min ".venv\Scripts\python.exe" -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000
    rem Give uvicorn a moment to boot
    ping -n 5 127.0.0.1 >nul
)

echo Opening dashboard in your browser...
start "" "http://127.0.0.1:8000"
endlocal
