@echo off
cd /d "%~dp0"
set "GOOGLE_APPLICATION_CREDENTIALS=C:\NEAM-secrets\firebase-admin.json"
set "NEAM_WEB_PUSH_KEY=C:\NEAM-secrets\web-push.pem"
if not exist "C:\NEAM-secrets\neam-server.key" goto missing
if not exist "C:\NEAM-secrets\neam-server.crt" goto missing
".venv\Scripts\python.exe" -m uvicorn app:app --host 10.5.25.253 --port 443 --ssl-keyfile "C:\NEAM-secrets\neam-server.key" --ssl-certfile "C:\NEAM-secrets\neam-server.crt"
pause
exit /b
:missing
echo Missing neam-server.key or neam-server.crt in C:\NEAM-secrets
pause
exit /b 1
