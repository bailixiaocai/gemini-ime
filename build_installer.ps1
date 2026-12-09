$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "[1/3] Building core application dist\GeminiIME\GeminiIME.exe..."
powershell -ExecutionPolicy Bypass -File (Join-Path $Root "build_exe.ps1")
if ($LASTEXITCODE -ne 0) {
    throw "build_exe.ps1 failed with exit code $LASTEXITCODE"
}

Write-Host "[2/3] Creating clean installer payload.zip (excluding runtime user data)..."
$DistDir = Join-Path $Root "dist\GeminiIME"
$StageDir = Join-Path $Root "build\installer_stage"
$PayloadDir = Join-Path $Root "build\installer_payload"
$PayloadZip = Join-Path $PayloadDir "payload.zip"

if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
if (Test-Path $PayloadDir) { Remove-Item -Recurse -Force $PayloadDir }
New-Item -ItemType Directory -Force -Path $PayloadDir | Out-Null

Copy-Item -Recurse -Force $DistDir $StageDir
foreach ($dirty in @("data\user_data.db", "data\config.json", "data\error.log")) {
    $dp = Join-Path $StageDir $dirty
    if (Test-Path $dp) { Remove-Item -Force $dp }
}

python -c "import os, zipfile
stage = r'$StageDir'
out_zip = r'$PayloadZip'
with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for r, dirs, files in os.walk(stage):
        for fn in files:
            fp = os.path.join(r, fn)
            rel = os.path.relpath(fp, stage)
            zf.write(fp, rel)
print('PAYLOAD_ZIP_BYTES=', os.path.getsize(out_zip))
"
if ($LASTEXITCODE -ne 0) {
    throw "Failed to build payload.zip"
}

Write-Host "[3/3] Packaging standalone single-file Gemini输入法_Setup.exe..."
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name GeminiSetup `
    --icon "assets\gemini.ico" `
    --paths "." `
    --add-data "build\installer_payload\payload.zip;payload" `
    --add-data "assets\gemini.ico;assets" `
    --add-data "assets\sprites\gemini_normal.png;assets\sprites" `
    --add-data "assets\sprites\gemini_avatar.png;assets\sprites" `
    --add-data "assets\sprites\gemini_cand_portrait_dark.png;assets\sprites" `
    "installer\setup_gui.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed for GeminiSetup with exit code $LASTEXITCODE"
}

$BuiltSetup = Join-Path $Root "dist\GeminiSetup.exe"
$FinalSetup = Join-Path $Root "Gemini输入法_Setup.exe"
Copy-Item -Force $BuiltSetup $FinalSetup
Write-Host "Installer built successfully: $FinalSetup"
