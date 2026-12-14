@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python trial.py
) else (
  py -3 trial.py
)
if errorlevel 1 pause
