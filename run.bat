@echo off
cd /d "%~dp0"
echo.
echo === PDF Montage ===
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install it from python.org/downloads
  echo IMPORTANT: tick "Add python.exe to PATH" on the first screen of the installer.
  echo Then double-click this file again.
  pause
  exit /b
)

if not exist .venv (
  echo First run: setting things up, this takes a few minutes...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)

echo.
echo Optional extras (tools stay hidden until these are installed):
echo   - LibreOffice  : Word / Excel / PowerPoint to PDF   (libreoffice.org)
echo   - Ghostscript  : PDF to PDF/A                         (ghostscript.com)
echo   - AI tools     : run "ant auth login" or set ANTHROPIC_API_KEY before starting
echo.
echo Starting. Your browser will open. Keep this window open while you use the site.
echo To stop: close this window.
echo.
start "" http://localhost:8000
python -m uvicorn app.main:app --port 8000
pause
