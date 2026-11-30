@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m agent %*
) else if exist "data\python-runtime\tools\python.exe" (
  "data\python-runtime\tools\python.exe" -m agent %*
) else (
  python -m agent %*
)
exit /b %errorlevel%
