@echo off
chcp 65001 >nul
title CrackArch userbot - login
cd /d "%~dp0"
echo Login to the account from AccountLink.txt
echo.
".venv\Scripts\python.exe" userbot.py login
echo.
pause
