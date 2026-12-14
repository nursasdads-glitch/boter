@echo off
chcp 65001 >nul
title CrackArch - groups + autoreply
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

if not exist "data\crackarch_user.session" (
    echo No Telethon session. Run userbot_login.bat first.
    echo.
    pause
    exit /b 1
)

echo Autoreply starts immediately and keeps working during the whole campaign.
echo Ctrl+C stops everything.
echo.

if "%~1"=="" (
    ".venv\Scripts\python.exe" userbot_campaign.py run
) else (
    ".venv\Scripts\python.exe" userbot_campaign.py run %*
)

set "CODE=%errorlevel%"
echo.
if "%CODE%"=="3" echo Another userbot window is already running - close it first.
if not "%CODE%"=="3" echo Finished. This window can be closed.
pause
