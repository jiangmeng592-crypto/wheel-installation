@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run 01_Setup_Windows.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe player.py
pause
