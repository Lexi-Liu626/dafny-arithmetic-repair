@echo off
REM Verification + fault localization only (skips LLM patch generation, no API key needed).
REM Example: scripts\run-faultloc.cmd verify examples\listing-1.2-abs-bug.dfy
REM check.dfy is written into the current directory: run one file at a time, from the repo root.
setlocal
set DOTNET_ROLL_FORWARD=LatestMajor
set APR_REPAIR_OFF=1
if "%APR_WORKDIR%"=="" set APR_WORKDIR=D:\c-dev\APRepair\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main
if "%APR_FAULTLOC_DIR%"=="" set APR_FAULTLOC_DIR=%~dp0..\results\faultloc
if not exist "%APR_FAULTLOC_DIR%" mkdir "%APR_FAULTLOC_DIR%"
"%APR_WORKDIR%\dafny\Binaries\net6.0\Dafny.exe" %*
