@echo off
cd /d "%~dp0"
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for /f "delims=" %%i in ('py -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
start "" "%PYDIR%\pythonw.exe" "%~dp0검은화면.py"
