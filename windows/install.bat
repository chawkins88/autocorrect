@echo off
rem Phone AutoCorrect for Windows - installer
setlocal
cd /d "%~dp0"
set "DIR=%LOCALAPPDATA%\PhoneAutoCorrect"
echo == Phone AutoCorrect installer ==
echo.

rem 1. Python
set "PYW="
for /f "delims=" %%P in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%P"
if not defined PYW (
  for /f "delims=" %%P in ('py -3 -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))" 2^>nul') do set "PYW=%%P"
)
if not defined PYW (
  echo Python 3 isn't installed.
  echo Get it free from https://www.python.org/downloads/  - tick "Add python.exe to PATH" - then run this again.
  echo Or open PowerShell and run:  winget install Python.Python.3.12
  pause
  exit /b 1
)
echo 1/3  Using Python: %PYW%

rem 2. Copy files (keeps what it has learned from you)
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*phone_autocorrect_windows.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
if not exist "%DIR%" mkdir "%DIR%"
echo 2/3  Copying files to %DIR% ...
copy /y phone_autocorrect_windows.py "%DIR%\" >nul
copy /y phone_autocorrect.py "%DIR%\" >nul
copy /y words.txt "%DIR%\" >nul
copy /y README.txt "%DIR%\" >nul

rem 3. Start with Windows
echo 3/3  Starting it automatically when you sign in...
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Phone AutoCorrect.lnk"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%LNK%');$s.TargetPath='%PYW%';$s.Arguments='\"%DIR%\phone_autocorrect_windows.py\"';$s.WorkingDirectory='%DIR%';$s.Save()"
start "" "%PYW%" "%DIR%\phone_autocorrect_windows.py"

echo.
echo Done! It's running now and will start by itself every time you sign in.
echo Ctrl+Alt+A pause/resume   Ctrl+Alt+X off/on for this app   Ctrl+Alt+Q quit
echo What it's doing: %DIR%\log.txt
pause
