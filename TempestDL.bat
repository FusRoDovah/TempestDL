@echo off
rem Starts TempestDL from source. The first start installs the dependencies.
cd /d "%~dp0"
if not exist ".venv\.ready3" (
    echo Installing dependencies, this takes a few minutes...
    if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto failed
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
    ".venv\Scripts\python.exe" tools\fetch_tools.py || goto failed
    echo ok> ".venv\.ready3"
)
start "" ".venv\Scripts\pythonw.exe" -m tempestdl
exit /b 0

:failed
echo.
echo Setup failed. The messages above show the reason.
echo Python 3.11 or newer is required: https://www.python.org/downloads/
pause
exit /b 1
