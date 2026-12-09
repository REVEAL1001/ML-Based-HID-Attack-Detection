@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=c:\Users\samba\AppData\Local\Microsoft\WindowsApps\python3.13.exe"
if not exist "%PYTHON%" (
  echo Python executable not found: %PYTHON%
  echo Update the PYTHON line in this file or run phase31_launcher.py using your Python interpreter.
  pause
  exit /b 1
)
"%PYTHON%" "%~dp0phase31_launcher.py"
if errorlevel 1 pause
endlocal
