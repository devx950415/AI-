@echo off
setlocal
pushd "%~dp0"
chcp 65001 >nul
title AI Sekisan

if not exist run.py goto notextracted

set "VENV=.venv-win"
set "PY=%VENV%\Scripts\python.exe"

"%PY%" -c "import pip" >nul 2>nul
if %errorlevel% equ 0 goto install

set "BASE="
call :find py -3
if not defined BASE call :find python
if not defined BASE goto nopython

type windows\first.txt
%BASE% -m venv --clear "%VENV%"
if %errorlevel% neq 0 goto failed

:install
fc /b requirements.txt "%VENV%\installed.txt" >nul 2>nul
if %errorlevel% equ 0 goto run
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt
if %errorlevel% neq 0 goto failed
copy /y requirements.txt "%VENV%\installed.txt" >nul

:run
"%PY%" run.py
if %errorlevel% neq 0 goto failed
popd
exit /b 0

:find
%* -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if %errorlevel% equ 0 set "BASE=%*"
exit /b 0

:nopython
type windows\nopython.txt
goto stop

:notextracted
echo Please extract the ZIP file first, then run start.bat again.
goto stop

:failed
type windows\failed.txt

:stop
echo.
pause
popd
exit /b 1
