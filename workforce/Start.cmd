@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python maestro.py %*
) else (
  py -3 maestro.py %*
)
if errorlevel 1 pause
