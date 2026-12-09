@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\publish_github.ps1" %*
if %errorlevel% neq 0 (
  echo.
  echo [Failed] Publish script exited with code %errorlevel%.
)
echo %* | findstr /I "NoPause" >nul 2>&1
if %errorlevel% neq 0 (
  echo.
  pause
)
