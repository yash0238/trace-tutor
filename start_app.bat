@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    set "PY=python"
)
echo Starting TRACE-Tutor at http://localhost:8501 ...
echo (first start takes 1-3 minutes: loading textbooks and models)
echo Keep this window open. Press Ctrl+C to stop.
"%PY%" launch_app.py
pause
