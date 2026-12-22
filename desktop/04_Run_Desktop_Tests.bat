@echo off
cd /d "%~dp0"
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
set screen_test_result=%errorlevel%
pause
exit /b %screen_test_result%
