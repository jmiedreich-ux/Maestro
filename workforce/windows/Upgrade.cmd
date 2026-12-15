@echo off
setlocal
for /d %%D in ("%ProgramFiles%\MaestroRuntime-*") do (
  if exist "%%~fD\pythonw.exe" (
    start "" "%%~fD\pythonw.exe" -B "%~dp0upgrade.py"
    exit /b
  )
)
echo No installed Maestro Runtime was found under Program Files.
pause
