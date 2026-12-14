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

rem A key saved in Windows (setx GEMINI_API_KEY ...) only reaches windows opened after the next sign-in.
rem Read it from the saved settings so the AI tools work right away. The key is never written to a file.
if not defined GEMINI_API_KEY for /f "tokens=2,*" %%a in ('reg query HKCU\Environment /v GEMINI_API_KEY 2^>nul ^| find "GEMINI_API_KEY"') do set "GEMINI_API_KEY=%%b"

echo.
echo Optional extras (tools stay hidden until these are installed):
echo   - LibreOffice  : Word / Excel / PowerPoint to PDF   (libreoffice.org)
echo   - Ghostscript  : PDF to PDF/A                         (ghostscript.com)
if defined GEMINI_API_KEY (
  echo   - AI tools     : on ^(Google Gemini key found^)
) else if defined ANTHROPIC_API_KEY (
  echo   - AI tools     : on ^(Anthropic Claude key found^)
) else (
  echo   - AI tools     : set a key first: setx GEMINI_API_KEY your-key ^(aistudio.google.com^)
  echo                    or set ANTHROPIC_API_KEY / run "ant auth login" for Claude
)
echo.
echo Starting. Your browser will open. Keep this window open while you use the site.
echo To stop: close this window.
echo.
start "" http://localhost:8000
python -m uvicorn app.main:app --port 8000
pause
