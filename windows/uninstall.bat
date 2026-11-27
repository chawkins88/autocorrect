@echo off
rem Phone AutoCorrect for Windows - uninstaller
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*phone_autocorrect_windows.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Phone AutoCorrect.lnk" >nul 2>&1
echo Phone AutoCorrect is stopped and won't start with Windows any more.
echo Your files (and what it learned) are still in %LOCALAPPDATA%\PhoneAutoCorrect - delete that folder to remove everything.
pause
