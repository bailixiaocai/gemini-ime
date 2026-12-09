@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo 正在请求管理员权限以安装 Gemini 智能输入法到系统...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "SRC=%ROOT%\dist\GeminiIME"
if not exist "%SRC%\GeminiIME.exe" (
    if exist "%ROOT%\GeminiIME.exe" (
        set "SRC=%ROOT%"
    ) else (
        echo [错误] 未找到 GeminiIME.exe，请先打包程序。
        pause
        exit /b 1
    )
)

set "DEST=C:\Program Files\GeminiIME"
echo [1/5] 正在关闭旧版 Gemini 输入法进程...
taskkill /F /IM GeminiIME.exe >nul 2>&1
timeout /t 1 /nobreak >nul

echo [2/5] 正在安装程序文件到 "%DEST%"...
if not exist "%DEST%" mkdir "%DEST%"
robocopy "%SRC%" "%DEST%" /E /R:2 /W:1 /NFL /NDL /NJH /NJS >nul
if %errorlevel% geq 8 (
    echo [错误] 复制文件到 "%DEST%" 失败，错误码 %errorlevel%。
    pause
    exit /b %errorlevel%
)

echo [3/5] 正在授予系统与现代应用读取权限...
icacls "%DEST%" /grant "*S-1-15-2-1:(OI)(CI)(RX)" /T /Q >nul 2>&1

set "DLL=%DEST%\_internal\assets\tsf\GeminiTSF.dll"
if not exist "%DLL%" set "DLL=%DEST%\assets\tsf\GeminiTSF.dll"
if not exist "%DLL%" (
    echo [错误] 找不到 GeminiTSF.dll: "%DLL%"
    pause
    exit /b 1
)

echo [4/5] 正在注册系统键盘 (TSF) 与开机就绪...
reg add "HKCU\Software\GeminiIME" /v "ExePath" /t REG_SZ /d "%DEST%\GeminiIME.exe" /f >nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "GeminiIME" /t REG_SZ /d "\"%DEST%\GeminiIME.exe\"" /f >nul
regsvr32 /s "%DLL%"
if %errorlevel% neq 0 (
    echo [错误] regsvr32 注册失败，错误码 %errorlevel%。
    pause
    exit /b %errorlevel%
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$tip='0804:{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}{8F5B7021-AC3D-4E9F-B246-7D3CA102F953}'; $list=Get-WinUserLanguageList; $zh=$list|Where-Object{$_.LanguageTag -like 'zh-Hans*'}|Select-Object -First 1; if($zh -and -not ($zh.InputMethodTips -contains $tip)){ $zh.InputMethodTips.Add($tip); Set-WinUserLanguageList $list -Force }" >nul 2>&1

echo [5/5] 正在启动 Gemini 智能输入法（无隐藏托盘图标）...
start "" explorer.exe "%DEST%\GeminiIME.exe"

echo.
echo [成功] 「Gemini 智能输入法」已安装完成！
echo - 已加入 Windows「已安装的键盘」列表，可用 Win + Space 与搜狗输入法来回切换；
echo - 切到搜狗时状态栏自动隐藏，切回 Gemini 时自动显示；
echo - 已清理隐藏托盘图标，开机自动静默就绪。
echo.
pause
