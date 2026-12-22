@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto missing
.venv\Scripts\python.exe simulator.py
pause
exit /b 0
:missing
echo Run 01_Setup_Windows.bat in this folder first.
pause
exit /b 1
