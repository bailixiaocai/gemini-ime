param(
    [string]$Version = "",
    [string]$Notes = "",
    [switch]$SkipBuild,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$MinGitCmd = Join-Path $env:LOCALAPPDATA "Programs\MinGit\cmd"
$GhBin = Join-Path $env:LOCALAPPDATA "Programs\gh-cli\bin"
$ExtraPaths = @()
if (Test-Path $MinGitCmd) { $ExtraPaths += $MinGitCmd }
if (Test-Path $GhBin) { $ExtraPaths += $GhBin }
if ($ExtraPaths.Count -gt 0) {
    $env:Path = ($ExtraPaths -join ";") + ";" + $env:Path
}

$VersionFile = Join-Path $Root "version.py"
$VersionText = Get-Content -Path $VersionFile -Raw -Encoding UTF8
$CurrentVer = "4.2.0"
if ($VersionText -match 'APP_VERSION\s*=\s*"([^"]+)"') {
    $CurrentVer = $Matches[1]
}

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "  Gemini 智能输入法 · 一键发布到 GitHub" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "当前版本: v$CurrentVer"
if ($DryRun) {
    Write-Host "[模式] DryRun 演练模式（仅检查环境、测试与隐私规则，不修改版本、不推送）" -ForegroundColor Yellow
}

if (-not $Version) {
    $InputVer = Read-Host "请输入要发布的新版本号（直接回车保持 v$CurrentVer）"
    $Version = if ([string]::IsNullOrWhiteSpace($InputVer)) { $CurrentVer } else { $InputVer.Trim().TrimStart("v", "V") }
} else {
    $Version = $Version.Trim().TrimStart("v", "V")
}

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "版本号格式无效: '$Version'（请使用如 4.2.0 或 4.3.0 的三段式版本号）"
}

if (-not $Notes) {
    $InputNotes = Read-Host "请输入本次更新说明（直接回车使用默认说明）"
    $Notes = if ([string]::IsNullOrWhiteSpace($InputNotes)) { "常规优化与问题修复" } else { $InputNotes.Trim() }
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "未找到 git 命令，请确认便携版 MinGit 或 Git for Windows 已安装。"
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "未找到 gh 命令，请确认 GitHub CLI 已安装。"
}

if (-not $DryRun) {
    Write-Host "[1/6] 检查 GitHub 登录状态..." -ForegroundColor Green
    gh auth status
    if ($LASTEXITCODE -ne 0) {
        throw "尚未登录 GitHub CLI，请先执行: gh auth login --web"
    }
} else {
    Write-Host "[1/6] [DryRun] 跳过在线鉴权，将准备发布 tag: v$Version" -ForegroundColor Yellow
}

if ($Version -ne $CurrentVer) {
    if ($DryRun) {
        Write-Host "[2/6] [DryRun] 计划将 version.py 更新为 APP_VERSION = `"$Version`"" -ForegroundColor Yellow
    } else {
        Write-Host "[2/6] 更新 version.py 版本号: $CurrentVer -> $Version..." -ForegroundColor Green
        $Updated = [regex]::Replace($VersionText, 'APP_VERSION\s*=\s*"[^"]+"', "APP_VERSION = `"$Version`"")
        [System.IO.File]::WriteAllText($VersionFile, $Updated, (New-Object System.Text.UTF8Encoding($false)))
    }
} else {
    Write-Host "[2/6] 版本号保持为 v$Version" -ForegroundColor Green
}

Write-Host "[3/6] 运行全部单元测试..." -ForegroundColor Green
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) {
    throw "单元测试未通过，已中止发布。"
}

$AsciiSetup = Join-Path $Root "build\GeminiIME-v$Version-Setup.exe"
if ($DryRun -or $SkipBuild) {
    Write-Host "[4/6] 跳过安装包重新打包（SkipBuild/DryRun）" -ForegroundColor Yellow
} else {
    Write-Host "[4/6] 正在打包新版 EXE 与单文件安装包 (v$Version)..." -ForegroundColor Green
    Stop-Process -Name GeminiIME -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "build_installer.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "build_installer.ps1 打包失败。"
    }
    $SetupSrc = Join-Path $Root "Gemini输入法_Setup.exe"
    if (-not (Test-Path $SetupSrc)) {
        throw "未找到打包输出: $SetupSrc"
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $Root "build") | Out-Null
    Copy-Item -Force $SetupSrc $AsciiSetup
}

Write-Host "[5/6] 检查 Git 暂存隐私规则（屏蔽词库/配置/打包产物）..." -ForegroundColor Green
if ($DryRun) {
    $Tracked = git ls-files
} else {
    git add -A
    $Tracked = git ls-files
}
$BadFiles = $Tracked | Where-Object { $_ -match '(^dist/|^build/|user_data\.db|config\.json|error\.log|\.exe$|\.lnk$|\.spec$)' -and $_ -notmatch 'GeminiTSF\.dll' }
if ($BadFiles) {
    throw "检测到不应提交的敏感或构建文件: $($BadFiles -join ', ')"
}

if ($DryRun) {
    Write-Host "[6/6] [DryRun] 演练通过！若正式运行将提交推送 main 并发布 Release v$Version（附件: $AsciiSetup）。" -ForegroundColor Yellow
    exit 0
}

$Pending = git status --porcelain
if ($Pending) {
    git commit -m "Release v$Version`: $Notes"
    if ($LASTEXITCODE -ne 0) { throw "git commit 失败。" }
}
git push origin main
if ($LASTEXITCODE -ne 0) { throw "git push 失败。" }

Write-Host "[6/6] 正在发布 GitHub Release v$Version..." -ForegroundColor Green
$ReleaseBody = @"
## Gemini 智能输入法 v$Version

$Notes

> 💡 首次运行个人开源安装包时，若 Windows SmartScreen 提示未知发布者，点击「更多信息 → 仍要运行」即可。
> 💡 安装或覆盖升级后，个人词库与皮肤设置保留在 ``%LOCALAPPDATA%\GeminiIME`` 不会丢失。
"@

gh release view "v$Version" *> $null
if ($LASTEXITCODE -eq 0) {
    if (-not (Test-Path $AsciiSetup)) {
        $SetupSrc = Join-Path $Root "Gemini输入法_Setup.exe"
        if (Test-Path $SetupSrc) {
            New-Item -ItemType Directory -Force -Path (Join-Path $Root "build") | Out-Null
            Copy-Item -Force $SetupSrc $AsciiSetup
        }
    }
    Write-Host "Release v$Version 已存在，正在更新 Release 说明并覆盖上传安装包..." -ForegroundColor Yellow
    gh release edit "v$Version" --title "Gemini 智能输入法 v$Version" --notes $ReleaseBody
    gh release upload "v$Version" $AsciiSetup --clobber
} else {
    if (-not (Test-Path $AsciiSetup)) {
        $SetupSrc = Join-Path $Root "Gemini输入法_Setup.exe"
        if (Test-Path $SetupSrc) {
            New-Item -ItemType Directory -Force -Path (Join-Path $Root "build") | Out-Null
            Copy-Item -Force $SetupSrc $AsciiSetup
        } else {
            throw "找不到用于上传的安装包: $AsciiSetup"
        }
    }
    gh release create "v$Version" $AsciiSetup --title "Gemini 智能输入法 v$Version" --notes $ReleaseBody
}
if ($LASTEXITCODE -ne 0) { throw "GitHub Release 发布失败。" }

Write-Host ""
Write-Host "✅ 发布完成！线上用户现可在输入法「设置 -> 版本与更新」检测到 v$Version。" -ForegroundColor Green
gh release view "v$Version" --json url,assets
