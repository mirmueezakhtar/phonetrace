@echo off
cd /d "%~dp0"
if not exist .venv\ready.txt (
  echo First start: installing PhoneTrace. This needs internet and takes a few minutes.
  py -3 -m venv .venv || (echo Please install Python 3.11+ from python.org ^(tick "Add Python to PATH"^), then run this again. & pause & exit /b 1)
  .venv\Scripts\python -m pip install -r requirements.txt || (echo Installation failed. Check the internet and run this again. & pause & exit /b 1)
  echo ok> .venv\ready.txt
)
start "" .venv\Scripts\pythonw -m phonetrace --gui
exit /b 0
