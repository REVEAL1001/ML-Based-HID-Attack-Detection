@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=C:\Users\samba\AppData\Local\Microsoft\WindowsApps\python3.13.exe"
if not exist "%PYTHON%" (
  echo Python 3.13 not found at expected location:
  echo %PYTHON%
  echo Update this path, or launch phase35_integrated_launcher.py with your installed Python.
  pause
  exit /b 1
)
"%PYTHON%" "%~dp0phase35_integrated_launcher.py"
if errorlevel 1 pause
