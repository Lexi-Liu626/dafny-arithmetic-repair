@echo off
REM Verification + fault localization only (skips LLM patch generation, no API key needed).
REM Upstream root: %APR_WORKDIR% first, then auto-detect common clone locations.
REM Output: %APR_FAULTLOC_DIR%\p.txt (defaults to results\faultloc).
REM check.dfy is written into the current directory: run one file at a time, from the repo root.
REM Example: scripts\run-faultloc.cmd verify examples\listing-1.2-abs-bug.dfy
setlocal
set DOTNET_ROLL_FORWARD=LatestMajor
set APR_REPAIR_OFF=1
set "APR_DIRNAME=APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main"
if not "%APR_WORKDIR%"=="" goto have_workdir
for %%D in ("%~dp0..\%APR_DIRNAME%" "%~dp0..\upstream\%APR_DIRNAME%" "%~dp0..\..\%APR_DIRNAME%" "%~dp0..\..\..\%APR_DIRNAME%" "%~dp0..") do (
  if exist "%%~fD\dafny\Binaries\net6.0\Dafny.exe" set "APR_WORKDIR=%%~fD"
)
:have_workdir
if "%APR_WORKDIR%"=="" goto no_workdir
if "%APR_FAULTLOC_DIR%"=="" set "APR_FAULTLOC_DIR=%~dp0..\results\faultloc"
if not exist "%APR_FAULTLOC_DIR%" mkdir "%APR_FAULTLOC_DIR%"
"%APR_WORKDIR%\dafny\Binaries\net6.0\Dafny.exe" %*
exit /b %ERRORLEVEL%
:no_workdir
echo [ERROR] Upstream repo not found: %APR_DIRNAME%
echo         Set APR_WORKDIR to its root, or clone it into .\upstream\, or next to this repo.
exit /b 1
