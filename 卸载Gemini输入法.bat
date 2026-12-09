@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo 正在请求管理员权限以卸载 Gemini 智能输入法...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "DEST=C:\Program Files\GeminiIME"
echo [1/4] 正在停止 Gemini 输入法进程...
taskkill /F /IM GeminiIME.exe >nul 2>&1
timeout /t 1 /nobreak >nul

echo [2/4] 正在从 Windows 系统键盘列表注销...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$tip='0804:{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}{8F5B7021-AC3D-4E9F-B246-7D3CA102F953}'; $list=Get-WinUserLanguageList; foreach($l in $list){[void]$l.InputMethodTips.Remove($tip)}; Set-WinUserLanguageList $list -Force" >nul 2>&1
if exist "%DEST%\_internal\assets\tsf\GeminiTSF.dll" regsvr32 /u /s "%DEST%\_internal\assets\tsf\GeminiTSF.dll"
if exist "%DEST%\assets\tsf\GeminiTSF.dll" regsvr32 /u /s "%DEST%\assets\tsf\GeminiTSF.dll"
if exist "%ROOT%\_internal\assets\tsf\GeminiTSF.dll" regsvr32 /u /s "%ROOT%\_internal\assets\tsf\GeminiTSF.dll"
if exist "%ROOT%\assets\tsf\GeminiTSF.dll" regsvr32 /u /s "%ROOT%\assets\tsf\GeminiTSF.dll"

echo [3/4] 正在清理开机自启与注册表配置...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "GeminiIME" /f >nul 2>&1
reg delete "HKCU\Software\GeminiIME" /f >nul 2>&1

echo [4/4] 正在删除程序目录 "%DEST%"...
if exist "%DEST%" rmdir /s /q "%DEST%"

echo.
echo [成功] 已完整卸载 Gemini 智能输入法。
echo.
pause
