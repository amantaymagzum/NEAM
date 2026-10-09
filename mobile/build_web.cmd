@echo off
cd /d "%~dp0"
xcopy "..\web_ui\*" "..\backend\web\" /E /I /Y
if errorlevel 1 goto failed
echo Ready web files copied to backend\web. Flutter is not needed for the website.
pause
exit /b 0
:failed
echo Copy failed. Check the web_ui folder.
pause
exit /b 1
