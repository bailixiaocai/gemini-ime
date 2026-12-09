$ErrorActionPreference = "Stop"
$TsfDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $TsfDir
$OutDir = Join-Path $Root "assets\tsf"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$ZigDir = python -c "import ziglang, os; print(os.path.dirname(ziglang.__file__))"
$ZigExe = Join-Path $ZigDir "zig.exe"
$env:ZIG_LIB_DIR = Join-Path $ZigDir "lib"
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $Root "build\zig-cache"
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $Root "build\zig-local"
New-Item -ItemType Directory -Force -Path $env:ZIG_GLOBAL_CACHE_DIR | Out-Null
New-Item -ItemType Directory -Force -Path $env:ZIG_LOCAL_CACHE_DIR | Out-Null

$OutDll = Join-Path $TsfDir "GeminiTSF.dll"
$TargetDll = Join-Path $OutDir "GeminiTSF.dll"

Set-Location $TsfDir
& $ZigExe c++ -target x86_64-windows-gnu -shared -O2 -s -DUNICODE -D_UNICODE `
    GeminiTSF.cpp GeminiTSF.def -lole32 -loleaut32 -luuid -ladvapi32 -o $OutDll

Copy-Item -Force $OutDll $TargetDll
Write-Host "Built TSF DLL:" $TargetDll
