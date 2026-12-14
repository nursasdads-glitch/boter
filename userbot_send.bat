@echo off
chcp 65001 >nul
title CrackArch userbot - send
cd /d "%~dp0"
echo Sending messages to groups from data\groups.txt
echo.
".venv\Scripts\python.exe" userbot.py send %*
echo.
pause
