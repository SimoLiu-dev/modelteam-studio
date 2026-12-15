@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $w=New-Object -ComObject WScript.Shell; $p=Join-Path ([Environment]::GetFolderPath('Desktop')) 'ModelTeam Studio.lnk'; if(Test-Path -LiteralPath $p){throw 'Shortcut already exists.'}; $s=$w.CreateShortcut($p); $s.TargetPath=(Get-Item -LiteralPath 'windows\menu.bat').FullName; $s.WorkingDirectory=(Get-Location).Path; $s.Save(); Write-Output $p"
pause
