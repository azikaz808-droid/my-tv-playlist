@echo off
setlocal
set "ADB=%~1"
if "%ADB%"=="" set "ADB=adb"
taskkill /F /IM adb.exe /T >nul 2>&1
del /F /Q "%TEMP%\adb.log" >nul 2>&1
"%ADB%" kill-server >nul 2>&1
"%ADB%" start-server
set "RC=%ERRORLEVEL%"
"%ADB%" devices
exit /b %RC%
