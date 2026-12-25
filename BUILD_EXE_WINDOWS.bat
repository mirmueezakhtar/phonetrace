@echo off
cd /d "%~dp0"
echo Building PhoneTrace.exe. This needs internet and takes a few minutes.
py -3 -m venv .buildenv || (echo Install Python 3.11+ from python.org first. & pause & exit /b 1)
.buildenv\Scripts\python -m pip install -r requirements.txt pyinstaller || (echo Install failed. & pause & exit /b 1)
.buildenv\Scripts\pyinstaller --clean phonetrace.spec || (echo Build failed. & pause & exit /b 1)
echo.
echo Done. Your program is: dist\PhoneTrace.exe
pause
