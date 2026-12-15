@echo off
call "%~dp0windows\bootstrap.bat" install
if errorlevel 1 exit /b 1
pause
