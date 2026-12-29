@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py.exe >nul 2>&1
if errorlevel 1 goto trypython
py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto trypython
py -3 -B -X utf8 -m orbuybag %*
goto finish
:trypython
python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto missing
python -B -X utf8 -m orbuybag %*
:finish
set "status=%errorlevel%"
if not "%status%"=="0" pause
popd
exit /b %status%
:missing
echo Python 3.11 or newer is required. See README.md for setup.
pause
popd
exit /b 1

