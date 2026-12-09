@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\publish_github.ps1" %*
set "PUB_RC=%errorlevel%"
if %PUB_RC% neq 0 (
  echo.
  echo [Failed] Publish script exited with code %PUB_RC%.
  echo(%* | findstr /I "NoPause" >nul 2>&1
  if errorlevel 1 (
    echo.
    pause
  )
  exit /b %PUB_RC%
)
echo(%* | findstr /I "NoPause" >nul 2>&1
if errorlevel 1 (
  echo.
  echo 发布成功，3 秒后自动关闭窗口...
  timeout /t 3 /nobreak >nul
)
exit /b 0
