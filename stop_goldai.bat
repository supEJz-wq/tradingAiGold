@echo off
setlocal
set PORT=8000
set FOUND=0

for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%PORT%" ^| findstr "LISTENING"') do (
    echo Stopping GoldAI backend on port %PORT% - PID %%p ...
    taskkill /PID %%p /T /F >nul 2>&1
    set FOUND=1
)

if "%FOUND%"=="1" (
    echo GoldAI backend stopped.
) else (
    echo Nothing is listening on port %PORT% - GoldAI backend is not running.
)

endlocal
