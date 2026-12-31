@echo off
rem Starts the program in this window. Close the window or press Ctrl+C to stop it.
rem The first time, it also sets up Python packages (needs internet).
cd /d "%~dp0"
set "PY_OK=import sys; v = sys.version_info; sys.exit(0 if (3, 10) <= v[:2] <= (3, 15) and v.releaselevel == 'final' else 1)"
if exist ".venv\Scripts\python.exe" goto packages
echo Setting up for the first time. This needs internet and takes a minute...
set "PYCMD="
for %%V in (3.13 3.14 3.15 3.12 3.11 3.10) do (
  if not defined PYCMD (
    py -%%V -c "%PY_OK%" >nul 2>&1 && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD (
  python -c "%PY_OK%" >nul 2>&1 && set "PYCMD=python"
)
if not defined PYCMD (
  echo Python 3.10 to 3.15 is needed, and none was found.
  echo Install Python 3.13 from https://www.python.org/downloads/ and open this file again.
  pause
  exit /b 1
)
%PYCMD% -m venv .venv
if errorlevel 1 (
  echo Couldn't set up Python. See the messages above.
  pause
  exit /b 1
)
:packages
".venv\Scripts\python.exe" -c "%PY_OK%" >nul 2>&1 || echo Warning: this was set up with a Python it isn't tested with. If it misbehaves, delete the .venv folder here and open this file again.
rem the exact, tested package versions (requirements.lock): installed the first time, and again when a new version needs others
fc /b requirements.lock ".venv\requirements.installed" >nul 2>&1
if not errorlevel 1 goto run
echo Installing the Python packages this version needs...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.lock
if errorlevel 1 (
  echo Couldn't install the Python packages. Check the internet connection and open this file again.
  if not exist ".venv\requirements.installed" (
    pause
    exit /b 1
  )
) else (
  copy /y requirements.lock ".venv\requirements.installed" >nul
)
:run
rem a double-clickable icon (the Desktop and the Start menu), made the first time and again if this folder moves
".venv\Scripts\python.exe" -m app --install-shortcut --if-needed
".venv\Scripts\python.exe" -m app %*
if errorlevel 1 pause
