@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Rebuild the Windows PowerShell module path after intermediary shells.
set "PSModulePath="
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
set "CATLABEL_RESULT=%ERRORLEVEL%"
rem A double click opens a window that closes with the error. It passes no options.
if not "%CATLABEL_RESULT%"=="0" if "%~1"=="" if not defined CI pause
exit /b %CATLABEL_RESULT%
