@echo off
chcp 65001 >nul
setlocal EnableExtensions
title CrackArch - run all
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "SESSION=data\crackarch_user.session"
set "MODES=auto / campaign / send / bot / login / check"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=auto"

echo ==========================================================
echo   CrackArch - unified launcher
echo   mode: %MODE%
echo   available: %MODES%
echo ==========================================================
echo.

rem ---------- 1. Python ----------
where python >nul 2>&1
if errorlevel 1 (
    echo [FAIL] Python not found in PATH.
    echo        Install Python 3.10+ and enable "Add python.exe to PATH".
    goto :fail
)
echo [1/5] Python found

rem ---------- 2. virtual environment ----------
if not exist ".venv\Scripts\python.exe" (
    echo [2/5] Creating .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [FAIL] Could not create .venv
        goto :fail
    )
) else (
    echo [2/5] .venv OK
)

rem ---------- 3. dependencies ----------
echo [3/5] Installing / checking dependencies ...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --timeout 120 --retries 5 -r requirements.txt
if errorlevel 1 (
    echo [FAIL] pip install -r requirements.txt failed - check the internet connection.
    goto :fail
)
".venv\Scripts\python.exe" -m pip show telethon >nul 2>&1
if errorlevel 1 (
    echo       telethon is not listed in requirements.txt - installing it for the userbot ...
    ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --timeout 120 --retries 5 telethon
    if errorlevel 1 (
        echo [FAIL] Could not install telethon - userbot commands will not work.
        goto :fail
    )
)
echo       dependencies OK

rem ---------- 4. config files ----------
echo [4/5] Checking config files ...
if not exist ".env" (
    echo [FAIL] .env not found - BOT_TOKEN and CHANNEL_ID are required.
    goto :fail
)
if not exist "AccountLink.txt" echo [WARN] AccountLink.txt not found - userbot commands will fail.
if not exist "data\groups.txt" echo [WARN] data\groups.txt not found - broadcast has no targets.

rem ---------- 5. mode dispatch ----------
if /i "%MODE%"=="check" goto :mode_check
if /i "%MODE%"=="login" goto :mode_login
if /i "%MODE%"=="bot"   goto :bot_then_done
if /i "%MODE%"=="send"  goto :bot_then_send
if /i "%MODE%"=="campaign" goto :bot_then_campaign
if /i "%MODE%"=="auto"  goto :bot_then_auto

echo [FAIL] Unknown mode "%MODE%". Use one of: %MODES%
goto :fail

:bot_then_done
call :start_bot
goto :done

:bot_then_send
call :start_bot
call :ensure_session
if errorlevel 1 goto :done
echo [i] Dry-run preview - nothing is sent yet:
".venv\Scripts\python.exe" userbot.py send --dry-run
if errorlevel 1 (
    echo [!] Broadcast skipped: add real groups to data\groups.txt first.
    goto :done
)
echo.
echo [i] Starting the real broadcast in a new window ...
echo     Do not start the autoreply until it finishes - both use one Telethon session.
start "CrackArch broadcast" cmd /c userbot_send.bat
goto :done

:bot_then_campaign
call :start_bot
call :ensure_session
if errorlevel 1 goto :done
echo [i] Stopping autoreply - it locks the Telethon session ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*autoreply_loop*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
timeout /t 3 /nobreak >nul
echo [i] Campaign: autoreply works from the start, then groups.
echo     This window stays alive to keep answering DMs. Ctrl+C stops it.
.venv\Scripts\python.exe userbot_campaign.py run
goto :done

:bot_then_auto
call :start_bot
call :ensure_session
if errorlevel 1 goto :done
echo [i] Starting autoreply in a new window - press Ctrl+C there to stop it ...
start "CrackArch autoreply" cmd /c userbot_autoreply_loop.bat
goto :done

:mode_login
call :ensure_session
goto :done

:mode_check
echo [5/5] Running diagnostics - nothing is started and nothing is sent.
echo.
echo --- check_setup.py: bot token, channel, bot rights ---
".venv\Scripts\python.exe" check_setup.py
echo.
echo --- userbot send --dry-run: groups and message texts ---
".venv\Scripts\python.exe" userbot.py send --dry-run
echo.
echo --- _check_all.py: storage, chart and message parsing self-test ---
".venv\Scripts\python.exe" _check_all.py
goto :done

rem ==========================================================
rem   helpers
rem ==========================================================

:start_bot
netstat -ano | findstr /c:"127.0.0.1:47832" | findstr /i "LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo [5/5] Bot is already running on port 47832 - not starting a second copy.
    goto :eof
)
echo [5/5] Starting bot in a new window ...
start "CrackArch bot" cmd /c run_bot.bat
goto :eof

:ensure_session
if exist "%SESSION%" (
    echo [i] Telethon session found: %SESSION%
    exit /b 0
)
echo [i] Telethon session missing - opening the login window ...
start "CrackArch login" cmd /c userbot_login.bat
echo     Enter the phone number and the code from Telegram in that window.
echo     Waiting up to 300 seconds for %SESSION% ...
set /a WAITED=0
:wait_session
if exist "%SESSION%" goto :session_ready
timeout /t 5 /nobreak >nul
set /a WAITED+=5
if %WAITED% lss 300 goto :wait_session
echo [!] Session was not created - userbot part skipped.
exit /b 1
:session_ready
echo [i] Session saved - continuing.
exit /b 0

:done
echo.
echo ==========================================================
echo   Finished. Windows opened above keep running independently.
echo ==========================================================
pause
exit /b 0

:fail
echo.
echo Launcher stopped because of the error above.
pause
exit /b 1
