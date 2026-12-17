# Start TRACE-Tutor (uses launch_app.py, which applies the required Python 3.13 asyncio fix)
Set-Location $PSScriptRoot
Write-Host "Starting TRACE-Tutor at http://localhost:8501 ..." -ForegroundColor Green
python launch_app.py
