@echo off
cd /d "%~dp0"
set NEAM_DEMO=
if not defined GOOGLE_APPLICATION_CREDENTIALS if exist "C:\NEAM-secrets\firebase-admin.json" set "GOOGLE_APPLICATION_CREDENTIALS=C:\NEAM-secrets\firebase-admin.json"
if not exist ".venv\Scripts\python.exe" (
  echo Run: python -m venv .venv
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
pause
