@echo off
call "%~dp0windows\bootstrap.bat" repair
if errorlevel 1 exit /b 1
pause
