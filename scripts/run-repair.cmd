@echo off
python "%~dp0run-repair.py" %*
exit /b %ERRORLEVEL%
