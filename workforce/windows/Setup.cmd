@echo off
cd /d "%~dp0"
if not exist "python.exe" (
 echo Use the built Windows x64 ZIP. See workforce/windows/README.md.
 pause
 exit /b 1
)
start "" "%~dp0pythonw.exe" -B "%~dp0installer.py"
