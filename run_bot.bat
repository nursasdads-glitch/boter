@echo off
chcp 65001 >nul
title CrackArch bot
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto fail
)

echo [2/3] Installing requirements...
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet --timeout 120 --retries 5 -r requirements.txt
if errorlevel 1 goto fail

echo [3/3] Starting CrackArch...
".venv\Scripts\python.exe" main.py
echo.
echo Bot stopped.
pause
exit /b 0

:fail
echo.
echo Failed. Check that Python is installed and internet works.
pause
exit /b 1
