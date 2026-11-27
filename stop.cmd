@echo off
rem Double-clickable launcher for stop.ps1
where pwsh >nul 2>nul
if %errorlevel%==0 (
    pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1" %*
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1" %*
)
pause
