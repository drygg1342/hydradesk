#Requires -Version 5.1
<#
.SYNOPSIS
    Compiles native Windows desktop launcher (HydraDesk.exe) and System Tray applet (HydraTray.exe)
    using the built-in .NET Framework 4.8 C# compiler (csc.exe) with zero external dependencies.
#>
[CmdletBinding()]
param(
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path $scriptDir "bin"
}

$cscCandidates = @(
    "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)

$csc = $null
foreach ($cand in $cscCandidates) {
    if (Test-Path -LiteralPath $cand) {
        $csc = $cand
        break
    }
}

if (-not $csc) {
    Write-Error "Could not locate .NET Framework 4.x csc.exe."
    exit 1
}

if (-not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

$traySrc = Join-Path $scriptDir "HydraTray.cs"
$trayExe = Join-Path $OutDir "HydraTray.exe"
$ctrlSrc = Join-Path $scriptDir "HydraDesk.cs"
$ctrlExe = Join-Path $OutDir "HydraDesk.exe"

Write-Host "[build-native] Using compiler: $csc"

Write-Host "[build-native] Compiling HydraTray.exe..."
& $csc /nologo /target:winexe /optimize+ /platform:anycpu `
    /r:System.Windows.Forms.dll `
    /r:System.Drawing.dll `
    /r:System.Web.Extensions.dll `
    "/out:$trayExe" `
    "$traySrc"

if ($LASTEXITCODE -ne 0) {
    Write-Error "HydraTray.cs compilation failed with exit code $LASTEXITCODE"
    exit $LASTEXITCODE
}

Write-Host "[build-native] Compiling HydraDesk.exe..."
& $csc /nologo /target:winexe /optimize+ /platform:anycpu `
    /r:System.Windows.Forms.dll `
    /r:System.Drawing.dll `
    /r:System.Web.Extensions.dll `
    "/out:$ctrlExe" `
    "$ctrlSrc"

if ($LASTEXITCODE -ne 0) {
    Write-Error "HydraDesk.cs compilation failed with exit code $LASTEXITCODE"
    exit $LASTEXITCODE
}

if (-not (Test-Path -LiteralPath $trayExe) -or -not (Test-Path -LiteralPath $ctrlExe)) {
    Write-Error "Expected binaries not found in $OutDir"
    exit 1
}

$traySize = (Get-Item -LiteralPath $trayExe).Length
$ctrlSize = (Get-Item -LiteralPath $ctrlExe).Length
Write-Host "[build-native] SUCCESS:"
Write-Host "  - $trayExe ($traySize bytes)"
Write-Host "  - $ctrlExe ($ctrlSize bytes)"
exit 0
