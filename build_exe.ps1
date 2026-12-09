$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Stop any stale GeminiIME process locking dist\GeminiIME files
Stop-Process -Name GeminiIME -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

$DistDir = Join-Path $Root "dist\GeminiIME"
$DistDataDir = Join-Path $DistDir "data"
$BackupDir = Join-Path $Root "build\_dist_data_backup"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
foreach ($fname in @("user_data.db", "config.json")) {
    $srcFile = Join-Path $DistDataDir $fname
    if (Test-Path $srcFile) {
        Copy-Item -Force $srcFile (Join-Path $BackupDir $fname)
    }
}

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name GeminiIME `
    --icon "assets\gemini.ico" `
    --add-data "data\pinyin.db;data" `
    --add-data "assets;assets" `
    main.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

# Restore preserved user data into freshly built dist\GeminiIME\data
New-Item -ItemType Directory -Force -Path $DistDataDir | Out-Null
foreach ($fname in @("user_data.db", "config.json")) {
    $bakFile = Join-Path $BackupDir $fname
    if (Test-Path $bakFile) {
        Copy-Item -Force $bakFile (Join-Path $DistDataDir $fname)
    }
}

# Copy installer/uninstaller scripts beside GeminiIME.exe
Copy-Item -Force (Join-Path $Root "安装Gemini输入法.bat") (Join-Path $DistDir "安装Gemini输入法.bat")
Copy-Item -Force (Join-Path $Root "卸载Gemini输入法.bat") (Join-Path $DistDir "卸载Gemini输入法.bat")

# Create shortcut in project root pointing to dist\GeminiIME\GeminiIME.exe
$ExePath = Join-Path $DistDir "GeminiIME.exe"
$LnkPath = Join-Path $Root "Gemini输入法.lnk"
$Wsh = New-Object -ComObject WScript.Shell
$Sc = $Wsh.CreateShortcut($LnkPath)
$Sc.TargetPath = $ExePath
$Sc.WorkingDirectory = $DistDir
$Sc.IconLocation = (Join-Path $Root "assets\gemini.ico")
$Sc.Description = "Gemini 智能输入法"
$Sc.Save()

Write-Host "Build completed: $ExePath"
Write-Host "Shortcut created: $LnkPath"
