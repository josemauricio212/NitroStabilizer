@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -c "import psutil, tkinter" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto error
)
if /I "%~1"=="canto" (
  ".venv\Scripts\python.exe" canto.py
) else (
  ".venv\Scripts\python.exe" main.py
)
if errorlevel 1 goto error
exit /b 0
:error
echo Falha. Instale Python 3.10 ou mais recente de python.org com launcher py e Tcl/Tk.
pause
exit /b 1
