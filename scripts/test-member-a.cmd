@echo off
setlocal
set "PYTHONPATH=%~dp0..\src"
python -m unittest discover -s "%~dp0..\tests" -v
exit /b %ERRORLEVEL%
