@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
title CrackArch - autoreply
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

:loop
".venv\Scripts\python.exe" userbot_campaign.py watch
set "CODE=!errorlevel!"

if "!CODE!"=="3" (
    echo.
    echo Another userbot window is already running ^(campaign or autoreply^).
    echo Close it first - Telegram session is only one.
    timeout /t 5 /nobreak >nul
    exit /b 0
)

if "!CODE!"=="0" (
    echo Autoreply stopped.
    exit /b 0
)

echo.
echo Autoreply crashed ^(code !CODE!^). Restarting in 10 seconds.
timeout /t 10 /nobreak >nul
goto loop
