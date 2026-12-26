@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r StudyFlow\requirements.txt
if errorlevel 1 goto fail
set AUTO_OPEN_BROWSER=1
.venv\Scripts\python.exe StudyFlow\app.py
exit /b
:fail
echo Setup failed. Install Python 3.11 and retry.
pause
