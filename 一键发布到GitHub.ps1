param(
    [string]$Version = "",
    [string]$Notes = "",
    [switch]$SkipBuild,
    [switch]$DryRun,
    [switch]$NoPause
)

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $Root "scripts\publish_github.ps1") @PSBoundParameters
exit $LASTEXITCODE
