@echo off
chcp 65001 >nul
title CrackArch userbot - find groups
cd /d "%~dp0"
echo Search groups by keywords. Nothing is sent without --join.
echo.
if "%~1"=="" (
    ".venv\Scripts\python.exe" group_finder.py search
) else (
    ".venv\Scripts\python.exe" group_finder.py search %*
)
echo.
pause
