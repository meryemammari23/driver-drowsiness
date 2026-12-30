@echo off
cd /d "%~dp0"
if not exist venv\Scripts\activate.bat (
  echo Environnement virtuel introuvable : voir README.md, etape 2.
  pause
  exit /b 1
)
call venv\Scripts\activate.bat
echo Application sur http://localhost:8000  (Ctrl+C pour arreter)
python web_app.py
pause
