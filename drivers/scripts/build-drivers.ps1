<#
.SYNOPSIS
    Builds, catalogs (inf2cat), and test-signs all three HydraDesk Control drivers.
.DESCRIPTION
    Locates MSBuild via vswhere and WDK 10 tools (inf2cat, signtool), builds
    drivers\HydraDrivers.sln for x64, generates signed .cat catalogs for
    Windows 10/11 x64, and signs .sys/.dll/.cat binaries with SHA-256.
#>
[CmdletBinding()]
param(
    [ValidateSet('Release', 'Debug')]
    [string]$Configuration = 'Release',
    [ValidateSet('x64')]
    [string]$Platform = 'x64',
    [string]$CertSubject = 'HydraDesk Control Test Driver Cert',
    [string]$TimestampUrl = '',
    [switch]$SkipSign
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$driversRoot = Split-Path -Parent $PSScriptRoot
$solutionPath = Join-Path $driversRoot 'HydraDrivers.sln'
$preflightScript = Join-Path $PSScriptRoot 'driver-preflight.ps1'

if (-not (Test-Path -LiteralPath $solutionPath)) {
    throw "Solution file not found: $solutionPath"
}

$preflightJson = & $preflightScript -Json
if ($LASTEXITCODE -ne 0) {
    throw 'driver-preflight.ps1 failed.'
}
$audit = $preflightJson | ConvertFrom-Json

if (-not $audit.toolchain.visual_studio.installed) {
    throw 'MSBuild / Visual Studio with C++ Desktop workload is not installed on this host.'
}
if (-not $audit.toolchain.wdk.wdk_installed) {
    throw 'Windows Driver Kit (WDK 10) is not installed on this host.'
}

$msbuild = [string]$audit.toolchain.visual_studio.msbuild_path
$inf2cat = [string]$audit.toolchain.wdk.inf2cat_path
$signtool = [string]$audit.toolchain.wdk.signtool_path

Write-Host ("Building {0} ({1}|{2}) using {3}" -f $solutionPath, $Configuration, $Platform, $msbuild) -ForegroundColor Cyan
& $msbuild $solutionPath "/p:Configuration=$Configuration" "/p:Platform=$Platform" '/m' '/nologo' '/v:minimal'
if ($LASTEXITCODE -ne 0) {
    throw "MSBuild failed with exit code $LASTEXITCODE."
}

$driverPackages = @(
    @{ Name = 'hydra_input_filter'; Binary = 'hydra_input_filter.sys'; Inf = 'hydra_input_filter.inf'; Cat = 'hydra_input_filter.cat' },
    @{ Name = 'hydra_vdisplay';     Binary = 'hydra_vdisplay.dll';     Inf = 'hydra_vdisplay.inf';     Cat = 'hydra_vdisplay.cat' },
    @{ Name = 'hydra_net_wfp';      Binary = 'hydra_net_wfp.sys';      Inf = 'hydra_net_wfp.inf';      Cat = 'hydra_net_wfp.cat' }
)

foreach ($pkg in $driverPackages) {
    $outDir = Join-Path $driversRoot ("build\{0}\{1}\{2}" -f $Platform, $Configuration, $pkg.Name)
    $srcInf = Join-Path $driversRoot ("{0}\{1}" -f $pkg.Name, $pkg.Inf)
    $dstInf = Join-Path $outDir $pkg.Inf
    $dstBin = Join-Path $outDir $pkg.Binary
    $dstCat = Join-Path $outDir $pkg.Cat

    if (-not (Test-Path -LiteralPath $dstBin)) {
        throw "Expected built driver binary missing: $dstBin"
    }
    if (-not (Test-Path -LiteralPath $dstInf)) {
        Copy-Item -LiteralPath $srcInf -Destination $dstInf -Force
    }

    if ($inf2cat -and (Test-Path -LiteralPath $inf2cat)) {
        Write-Host ("Generating catalog for {0} via inf2cat..." -f $pkg.Name) -ForegroundColor Cyan
        & $inf2cat "/driver:$outDir" '/os:10_X64' '/uselocaltime'
        if ($LASTEXITCODE -ne 0) {
            throw "inf2cat failed for $($pkg.Name) with exit code $LASTEXITCODE."
        }
    } else {
        Write-Warning "inf2cat.exe not found; skipping catalog generation for $($pkg.Name)."
    }

    if (-not $SkipSign) {
        if (-not $signtool -or (-not (Test-Path -LiteralPath $signtool))) {
            throw 'signtool.exe not found; pass -SkipSign to build unsigned binaries.'
        }

        $filesToSign = @($dstBin)
        if (Test-Path -LiteralPath $dstCat) {
            $filesToSign += $dstCat
        }

        foreach ($f in $filesToSign) {
            Write-Host ("Signing {0}..." -f $f) -ForegroundColor Green
            $signArgs = @('sign', '/v', '/s', 'My', '/n', $CertSubject, '/fd', 'SHA256')
            if ($TimestampUrl) {
                $signArgs += @('/tr', $TimestampUrl, '/td', 'SHA256')
            }
            $signArgs += $f

            & $signtool @signArgs
            if ($LASTEXITCODE -ne 0) {
                throw "signtool failed on $f with exit code $LASTEXITCODE."
            }
        }
    }
}

Write-Host ("Build completed cleanly for {0}|{1}." -f $Configuration, $Platform) -ForegroundColor Green
exit 0
