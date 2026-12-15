@echo off
rem Builds dist\TempestDL\TempestDL.exe, complete with FFmpeg and Deno.
rem Installs what the build needs first.
setlocal
cd /d "%~dp0"
title Building TempestDL
set "APP=%CD%\dist\TempestDL"

rem A running program locks its own file, so it could not be replaced.
if exist "%APP%\TempestDL.exe" (
    2>nul (>>"%APP%\TempestDL.exe" call ) || goto running
)

echo [1/3] Checking dependencies. The first time takes a few minutes...
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto nopython
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements-dev.txt || goto failed
".venv\Scripts\python.exe" tools\fetch_tools.py || goto failed

echo [2/3] Building. This takes one to three minutes...
echo       Lines with INFO or WARNING are normal.
".venv\Scripts\python.exe" -m PyInstaller TempestDL.spec --noconfirm --log-level WARN --distpath build\out || goto failed

echo [3/3] Copying to dist\TempestDL...
robocopy "bin" "build\out\TempestDL\bin" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto failed
robocopy "build\out\TempestDL" "%APP%" /MIR /R:2 /W:1 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto failed
rmdir /s /q build

echo.
echo Done: %APP%\TempestDL.exe
echo Keep the whole TempestDL folder together when you move or share it.
pause
exit /b 0

:running
echo TempestDL is still running. Close it and start build.bat again.
pause
exit /b 1

:nopython
echo.
echo Python 3.11 or newer is required: https://www.python.org/downloads/
pause
exit /b 1

:failed
echo.
echo Build failed. The messages above show the reason.
pause
exit /b 1
