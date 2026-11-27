@echo off
rem Double-click to start OldPad Display on Windows.
setlocal
cd /d "%~dp0"
title OldPad Display
if exist ".venv\Scripts\python.exe" goto run

echo First start: installing what OldPad Display needs (takes about a minute)...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo Python 3 is not installed. Get it free from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup. Then run this file again.
  pause
  exit /b 1
)
%PY% -m venv .venv || goto fail
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto fail

:run
".venv\Scripts\python.exe" oldpad_display.py %*
pause
exit /b 0

:fail
echo.
echo Setup failed. See the messages above.
rmdir /s /q .venv 2>nul
pause
exit /b 1
