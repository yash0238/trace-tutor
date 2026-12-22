@echo off
REM TRACE-Tutor one-time setup for Windows. Run after installing Python 3.12 and Ollama.
cd /d "%~dp0"
echo ============================================================
echo  TRACE-Tutor setup  (takes 10-30 minutes, needs internet)
echo ============================================================

where py >nul 2>nul && (set "BASE=py -3.12") || (set "BASE=python")
echo.
echo [1/4] Creating a private Python environment in .venv ...
if not exist ".venv\Scripts\python.exe" (
    %BASE% -m venv .venv || goto :nopython
)
".venv\Scripts\python.exe" --version || goto :nopython

echo.
echo [2/4] Installing Python packages (about 3 GB, the longest step) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :pipfail

echo.
echo [3/4] Downloading the local AI models with Ollama (about 4 GB) ...
where ollama >nul 2>nul || goto :noollama
ollama pull phi3
ollama pull llama3.2:3b

echo.
echo [4/4] Checking optional photo reading (Tesseract) ...
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
    echo Tesseract found - photo questions will work.
) else (
    echo Tesseract NOT found - the app works, but photo questions need it. See INSTALL_GUIDE.md step 3.
)

echo.
echo ============================================================
echo  Setup finished. Double-click start_app.bat to run TRACE-Tutor.
echo ============================================================
pause
exit /b 0

:nopython
echo.
echo ERROR: Python 3.12 was not found. Install it from https://www.python.org/downloads/
echo        and tick "Add python.exe to PATH" during installation. Then run this file again.
pause
exit /b 1

:pipfail
echo.
echo ERROR: package installation failed. Check your internet connection and run this file again.
echo        If it keeps failing, see "Troubleshooting" in INSTALL_GUIDE.md.
pause
exit /b 1

:noollama
echo.
echo ERROR: Ollama was not found. Install it from https://ollama.com/download , restart
echo        the computer, then run this file again.
pause
exit /b 1
