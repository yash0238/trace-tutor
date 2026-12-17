@echo off
powershell -ExecutionPolicy Bypass -File "%~dp0share_app.ps1" %*
pause
