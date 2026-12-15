@echo off
REM agentchattr — starts the server only
cd /d "%~dp0.."

call "%~dp0bootstrap.bat" chat
if errorlevel 1 exit /b 1
call .venv\Scripts\activate.bat

python run.py
echo.
echo === Server exited with code %ERRORLEVEL% ===
pause
