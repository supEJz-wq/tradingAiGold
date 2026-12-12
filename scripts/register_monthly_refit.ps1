# Registers the GoldAI monthly refit task (1st of month, 09:00) via schtasks.
# Safe to re-run (/f overwrites). Remove with:
#   schtasks /delete /tn GoldAI-MonthlyRefit /f

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Script = Join-Path $Root "scripts\monthly_refit.py"

if (-not (Test-Path $Python)) { throw "Python not found at $Python" }

$Command = "`"$Python`" `"$Script`""
schtasks /create /tn "GoldAI-MonthlyRefit" /tr $Command /sc MONTHLY /d 1 /st 09:00 /f

Write-Host "Registered GoldAI-MonthlyRefit (monthly, day 1, 09:00)."
schtasks /query /tn "GoldAI-MonthlyRefit" /fo LIST | Select-String "TaskName|Schedule|Next Run"
