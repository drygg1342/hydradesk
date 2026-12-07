<#
.SYNOPSIS
    End-to-end automated release packager for HydraDesk Control (Windows x64).
.DESCRIPTION
    1. Validates (or builds) ui\dist production frontend bundle.
    2. Compiles native C# .NET 4.8 binaries (ui\native\bin\HydraDesk.exe & HydraTray.exe).
    3. Stages clean portable layout under release\HydraDesk-portable\.
    4. Creates release\HydraDesk-win64.zip.
    5. Generates SHA-256 checksum manifest (release\SHA256SUMS.txt & release\release-manifest.json).
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\installer\build-release.ps1
#>
[CmdletBinding()]
param(
    [string]$Version = '1.0.0',
    [string]$OutputRoot = '',
    [switch]$ForceRebuild,
    [switch]$SkipFrontendBuild,
    [switch]$SkipNativeBuild,
    [switch]$AllowIncomplete
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:RepoRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $OutputRoot = Join-Path -Path $script:RepoRoot -ChildPath 'release'
}

function Write-Step {
    param([string]$Message)
    Write-Host "[build-release] $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "[build-release] OK: $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "[build-release] WARN: $Message" -ForegroundColor Yellow
}

function Join-PathSegments {
    param(
        [Parameter(Mandatory = $true)][string]$Base,
        [Parameter(Mandatory = $true)][string[]]$Segments
    )
    $cur = $Base
    foreach ($seg in $Segments) {
        $cur = Join-Path -Path $cur -ChildPath $seg
    }
    return $cur
}

function Copy-TreeFiltered {
    param(
        [Parameter(Mandatory = $true)][string]$SourceDir,
        [Parameter(Mandatory = $true)][string]$DestDir,
        [string[]]$ExcludeDirs = @('__pycache__', 'node_modules', '.git', '.venv', 'venv', 'artifacts', 'dist-tmp')
    )
    if (-not (Test-Path -LiteralPath $SourceDir)) {
        return
    }
    if (-not (Test-Path -LiteralPath $DestDir)) {
        New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
    }
    $children = Get-ChildItem -LiteralPath $SourceDir -Force
    foreach ($child in $children) {
        if ($child.PSIsContainer) {
            if ($ExcludeDirs -contains $child.Name) {
                continue
            }
            $nextDest = Join-Path -Path $DestDir -ChildPath $child.Name
            Copy-TreeFiltered -SourceDir $child.FullName -DestDir $nextDest -ExcludeDirs $ExcludeDirs
        }
        else {
            if ($child.Extension -eq '.pyc' -or $child.Extension -eq '.pyo') {
                continue
            }
            Copy-Item -LiteralPath $child.FullName -Destination (Join-Path -Path $DestDir -ChildPath $child.Name) -Force
        }
    }
}

# ---------------------------------------------------------------------------
# Step 1: Validate / Build React Frontend (ui\dist)
# ---------------------------------------------------------------------------

Write-Step "Building HydraDesk Control v$Version release from $script:RepoRoot"

$uiDistDir = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'dist')
$uiDistIndex = Join-Path -Path $uiDistDir -ChildPath 'index.html'
$uiFrontendDir = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'frontend')

if ((-not $SkipFrontendBuild) -and ($ForceRebuild -or (-not (Test-Path -LiteralPath $uiDistIndex)))) {
    $pkgJson = Join-Path -Path $uiFrontendDir -ChildPath 'package.json'
    if (Test-Path -LiteralPath $pkgJson) {
        Write-Step 'Building React frontend (ui\frontend -> ui\dist)...'
        $npmCmd = Get-Command -Name 'npm' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -eq $npmCmd) {
            throw 'npm is required to build ui\frontend but was not found in PATH.'
        }
        Push-Location $uiFrontendDir
        try {
            $nodeMods = Join-Path -Path $uiFrontendDir -ChildPath 'node_modules'
            if (-not (Test-Path -LiteralPath $nodeMods)) {
                & $npmCmd.Source install
                if ($LASTEXITCODE -ne 0) {
                    throw "npm install failed with exit code $LASTEXITCODE"
                }
            }
            & $npmCmd.Source run build
            if ($LASTEXITCODE -ne 0) {
                throw "npm run build failed with exit code $LASTEXITCODE"
            }
        }
        finally {
            Pop-Location
        }
    }
}

if (-not (Test-Path -LiteralPath $uiDistIndex)) {
    if ($AllowIncomplete) {
        Write-Warn "ui\dist\index.html not found (continuing due to -AllowIncomplete)."
    }
    else {
        throw "Frontend bundle validation failed: missing $uiDistIndex"
    }
}
else {
    Write-Ok "Validated frontend bundle: $uiDistIndex"
}

# ---------------------------------------------------------------------------
# Step 2: Compile Native WinForms Binaries (HydraDesk.exe & HydraTray.exe)
# ---------------------------------------------------------------------------

$nativeBinDir = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'bin')
$controlExe = Join-Path -Path $nativeBinDir -ChildPath 'HydraDesk.exe'
$trayExe = Join-Path -Path $nativeBinDir -ChildPath 'HydraTray.exe'
$buildNativePs1 = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'build-native.ps1')

if ((-not $SkipNativeBuild) -and ($ForceRebuild -or (-not (Test-Path -LiteralPath $controlExe)) -or (-not (Test-Path -LiteralPath $trayExe)))) {
    if (Test-Path -LiteralPath $buildNativePs1) {
        Write-Step 'Compiling native C# binaries via ui\native\build-native.ps1 ...'
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $buildNativePs1
        if ($LASTEXITCODE -ne 0) {
            throw "Native build failed with exit code $LASTEXITCODE"
        }
    }
}

foreach ($binPath in @($controlExe, $trayExe)) {
    if (-not (Test-Path -LiteralPath $binPath)) {
        if ($AllowIncomplete) {
            Write-Warn "Native binary missing: $binPath (continuing due to -AllowIncomplete)"
        }
        else {
            throw "Native binary validation failed: missing $binPath"
        }
    }
    else {
        $binInfo = Get-Item -LiteralPath $binPath
        if ($binInfo.Length -le 0) {
            throw "Native binary is empty: $binPath"
        }
        Write-Ok "Validated native binary: $($binInfo.Name) ($($binInfo.Length) bytes)"
    }
}

# ---------------------------------------------------------------------------
# Step 3: Stage Portable Layout under release\HydraDesk-portable\
# ---------------------------------------------------------------------------

$portableDir = Join-Path -Path $OutputRoot -ChildPath 'HydraDesk-portable'
$zipPath = Join-Path -Path $OutputRoot -ChildPath 'HydraDesk-win64.zip'

if (-not (Test-Path -LiteralPath $OutputRoot)) {
    New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null
}
if (Test-Path -LiteralPath $portableDir) {
    Write-Step "Cleaning previous staging directory: $portableDir"
    Remove-Item -LiteralPath $portableDir -Recurse -Force
}
New-Item -ItemType Directory -Path $portableDir -Force | Out-Null

Write-Step "Staging portable layout -> $portableDir"

# Required runtime directories
foreach ($relDir in @('engine', 'service', 'cli')) {
    $src = Join-Path -Path $script:RepoRoot -ChildPath $relDir
    $dst = Join-Path -Path $portableDir -ChildPath $relDir
    if (Test-Path -LiteralPath $src) {
        Copy-TreeFiltered -SourceDir $src -DestDir $dst
    }
    elseif (-not $AllowIncomplete) {
        throw "Required directory missing: $src"
    }
}

# Frontend static dist & native binaries
if (Test-Path -LiteralPath $uiDistDir) {
    Copy-TreeFiltered -SourceDir $uiDistDir -DestDir (Join-PathSegments -Base $portableDir -Segments @('ui', 'dist'))
}
if (Test-Path -LiteralPath $nativeBinDir) {
    Copy-TreeFiltered -SourceDir $nativeBinDir -DestDir (Join-PathSegments -Base $portableDir -Segments @('ui', 'native', 'bin'))
}

# Kernel driver suite (sources + WDK build/install scripts)
$driversSrc = Join-Path -Path $script:RepoRoot -ChildPath 'drivers'
if (Test-Path -LiteralPath $driversSrc) {
    Copy-TreeFiltered -SourceDir $driversSrc -DestDir (Join-Path -Path $portableDir -ChildPath 'drivers')
}

# Installer scripts & one-click launcher
$installerDst = Join-Path -Path $portableDir -ChildPath 'installer'
New-Item -ItemType Directory -Path $installerDst -Force | Out-Null
foreach ($instFile in @('HydraSetup.ps1', 'HydraDesk.iss', 'start-hydradesk.cmd')) {
    $srcFile = Join-Path -Path $PSScriptRoot -ChildPath $instFile
    if (Test-Path -LiteralPath $srcFile) {
        Copy-Item -LiteralPath $srcFile -Destination (Join-Path -Path $installerDst -ChildPath $instFile) -Force
    }
}
$rootStartCmd = Join-Path -Path $PSScriptRoot -ChildPath 'start-hydradesk.cmd'
if (Test-Path -LiteralPath $rootStartCmd) {
    Copy-Item -LiteralPath $rootStartCmd -Destination (Join-Path -Path $portableDir -ChildPath 'start-hydradesk.cmd') -Force
}

# Top-level docs & metadata
foreach ($topFile in @('README.md', 'pyproject.toml')) {
    $srcFile = Join-Path -Path $script:RepoRoot -ChildPath $topFile
    if (Test-Path -LiteralPath $srcFile) {
        Copy-Item -LiteralPath $srcFile -Destination (Join-Path -Path $portableDir -ChildPath $topFile) -Force
    }
}
$docsDst = Join-Path -Path $portableDir -ChildPath 'docs'
New-Item -ItemType Directory -Path $docsDst -Force | Out-Null
foreach ($docFile in @('ARCHITECTURE.md', 'SPEC.md', 'ENVIRONMENT.md')) {
    $srcDoc = Join-PathSegments -Base $script:RepoRoot -Segments @('docs', $docFile)
    if (Test-Path -LiteralPath $srcDoc) {
        Copy-Item -LiteralPath $srcDoc -Destination (Join-Path -Path $docsDst -ChildPath $docFile) -Force
    }
}

$buildTimestamp = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
Set-Content -LiteralPath (Join-Path -Path $portableDir -ChildPath 'VERSION.txt') -Value "$Version ($buildTimestamp)" -Encoding UTF8

# ---------------------------------------------------------------------------
# Step 4: Package Portable ZIP Archive
# ---------------------------------------------------------------------------

if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}

Write-Step "Creating archive: $zipPath"
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $portableDir,
    $zipPath,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $true
)

$zipItem = Get-Item -LiteralPath $zipPath
$zipSizeMB = [Math]::Round($zipItem.Length / 1MB, 2)
Write-Ok "Created $zipPath ($zipSizeMB MB)"

# ---------------------------------------------------------------------------
# Step 5: Generate SHA-256 Checksum Manifest
# ---------------------------------------------------------------------------

Write-Step 'Computing SHA-256 checksums...'

$checksumTargets = @(
    @{ Label = 'HydraDesk-win64.zip'; Path = $zipPath },
    @{ Label = 'HydraDesk-portable/ui/native/bin/HydraDesk.exe'; Path = (Join-PathSegments -Base $portableDir -Segments @('ui', 'native', 'bin', 'HydraDesk.exe')) },
    @{ Label = 'HydraDesk-portable/ui/native/bin/HydraTray.exe'; Path = (Join-PathSegments -Base $portableDir -Segments @('ui', 'native', 'bin', 'HydraTray.exe')) },
    @{ Label = 'HydraDesk-portable/cli/hydractl.py'; Path = (Join-PathSegments -Base $portableDir -Segments @('cli', 'hydractl.py')) },
    @{ Label = 'HydraDesk-portable/installer/HydraSetup.ps1'; Path = (Join-PathSegments -Base $portableDir -Segments @('installer', 'HydraSetup.ps1')) },
    @{ Label = 'HydraDesk-portable/start-hydradesk.cmd'; Path = (Join-Path -Path $portableDir -ChildPath 'start-hydradesk.cmd') }
)

$shaLines = @()
$manifestFiles = @()
foreach ($entry in $checksumTargets) {
    if (Test-Path -LiteralPath $entry.Path) {
        $hashObj = Get-FileHash -LiteralPath $entry.Path -Algorithm SHA256
        $fileObj = Get-Item -LiteralPath $entry.Path
        $hashLower = $hashObj.Hash.ToLowerInvariant()
        $shaLines += "$hashLower  $($entry.Label)"
        $manifestFiles += [ordered]@{
            file   = $entry.Label
            bytes  = $fileObj.Length
            sha256 = $hashLower
        }
    }
}

$shaSumsPath = Join-Path -Path $OutputRoot -ChildPath 'SHA256SUMS.txt'
Set-Content -LiteralPath $shaSumsPath -Value ($shaLines -join "`r`n") -Encoding UTF8

$stagedCount = @(Get-ChildItem -LiteralPath $portableDir -Recurse -File).Count
$releaseManifest = [ordered]@{
    product      = 'HydraDesk Control'
    version      = $Version
    arch         = 'win64'
    built_at     = $buildTimestamp
    staged_files = $stagedCount
    zip_path     = $zipPath
    zip_bytes    = $zipItem.Length
    checksums    = $manifestFiles
}
$manifestPath = Join-Path -Path $OutputRoot -ChildPath 'release-manifest.json'
$releaseManifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $manifestPath -Encoding UTF8

Write-Ok "Checksums written to $shaSumsPath"
Write-Ok "Release manifest written to $manifestPath"
Write-Host ''
Write-Host "Release Summary:" -ForegroundColor White
Write-Host "  Portable Dir : $portableDir ($stagedCount files)"
Write-Host "  ZIP Archive  : $zipPath ($zipSizeMB MB)"
Write-Host "  SHA-256 File : $shaSumsPath"
foreach ($line in $shaLines) {
    Write-Host "  $line"
}
