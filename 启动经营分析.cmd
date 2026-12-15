@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" (
 ".venv\Scripts\python.exe" -B run_studio.py %*
) else (
 python -B run_studio.py %*
)
if errorlevel 1 pause
endlocal
