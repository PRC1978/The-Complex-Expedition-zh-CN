@echo off
setlocal
where py.exe >nul 2>nul
if errorlevel 1 goto try_python
py -3 -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto try_python
py -3 "%~dp0install.py" %*
goto finish
:try_python
python -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto no_python
python "%~dp0install.py" %*
goto finish
:no_python
echo Python 3.10 or newer is required. See README.md.
pause
exit /b 1
:finish
set "INSTALL_RESULT=%ERRORLEVEL%"
pause
exit /b %INSTALL_RESULT%
