@echo off
setlocal
cd /d "%~dp0.."
chcp 65001 >nul
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 bootstrap.py %1
) else (
    python -X utf8 bootstrap.py %1
)
if errorlevel 1 (
    echo Setup failed. Check the message above. Python 3.12+ with Tcl/Tk is required.
    pause
    exit /b 1
)
exit /b 0
