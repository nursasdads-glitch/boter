@echo off
chcp 65001 >nul
title CrackArch - autoreply
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

echo Autoreply only. Ctrl+C stops it.
echo For groups + autoreply together use userbot_campaign.bat
echo.
".venv\Scripts\python.exe" userbot_campaign.py watch
set "CODE=%errorlevel%"
if "%CODE%"=="3" echo Another userbot window is already running - close it first.
pause
