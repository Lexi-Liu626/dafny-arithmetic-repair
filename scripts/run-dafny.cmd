@echo off
REM Plain verification. Example: scripts\run-dafny.cmd verify examples\listing-1.1-example.dfy
setlocal
set DOTNET_ROLL_FORWARD=LatestMajor
if "%APR_WORKDIR%"=="" set APR_WORKDIR=D:\c-dev\APRepair\APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs-main
"%APR_WORKDIR%\dafny\Binaries\net6.0\Dafny.exe" %*
