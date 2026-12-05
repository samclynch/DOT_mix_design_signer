@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo   SCDOT Submittal Stamper - Windows Build
echo ==========================================
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher not found. Install Python 3.11+ and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist .venv (
  py -3 -m venv .venv
  if errorlevel 1 goto fail
)
call .venv\Scripts\activate.bat
py -m pip install --upgrade pip
if errorlevel 1 goto fail
py -m pip install -r requirements.txt
if errorlevel 1 goto fail
py -m PyInstaller --noconfirm --clean --onefile --windowed --name SCDOT_Submittal_Stamper app.py
if errorlevel 1 goto fail
echo.
echo Build complete:
echo %CD%\dist\SCDOT_Submittal_Stamper.exe
pause
exit /b 0
:fail
echo.
echo Build failed. Review the error messages above.
pause
exit /b 1
