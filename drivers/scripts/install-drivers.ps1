<#
.SYNOPSIS
    Safely installs the HydraDesk Control driver suite with registry backup & automatic rollback.
.DESCRIPTION
    Requires Administrator privileges. Installs:
      1. hydra_input_filter.sys (KMDF upper filter for Keyboard & Mouse classes)
      2. hydra_vdisplay.dll     (UMDF 2.0 + IddCx 1.4 root-enumerated virtual display)
      3. hydra_net_wfp.sys      (WFP ALE Bind/Connect Redirect v4 callout)

    Before modifying Keyboard/Mouse UpperFilters, saves a timestamped JSON backup to
    %ProgramData%\HydraDesk\driver-backups\ and automatically rolls back on error.
#>
[CmdletBinding()]
param(
    [ValidateSet('Release', 'Debug')]
    [string]$Configuration = 'Release',
    [ValidateSet('x64')]
    [string]$Platform = 'x64',
    [switch]$SkipInputFilter,
    [switch]$SkipVDisplay,
    [switch]$SkipNetWfp,
    [switch]$Force,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$KbdClassKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4D36E96B-E325-11CE-BFC1-08002BE10318}'
$MouClassKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4D36E96F-E325-11CE-BFC1-08002BE10318}'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-UpperFiltersValue {
    param([string]$RegPath)
    $props = Get-ItemProperty -LiteralPath $RegPath -ErrorAction Stop
    if ($props.PSObject.Properties['UpperFilters'] -and $null -ne $props.UpperFilters) {
        return @($props.UpperFilters)
    }
    return @()
}

function Set-UpperFiltersValue {
    param(
        [string]$RegPath,
        [string[]]$Values
    )
    Set-ItemProperty -LiteralPath $RegPath -Name 'UpperFilters' -Value $Values -Type MultiString -ErrorAction Stop
}

function Insert-FilterBeforeClassDriver {
    param(
        [string[]]$CurrentFilters,
        [string]$FilterName,
        [string]$ClassDriverName
    )
    # Remove any prior duplicate entry first
    $cleaned = @($CurrentFilters | Where-Object { $_ -and ($_ -ne $FilterName) })
    $result = New-Object System.Collections.Generic.List[string]
    $inserted = $false

    # In Windows PnP UpperFilters (REG_MULTI_SZ), entries attach bottom-to-top.
    # hydra_input_filter MUST attach BELOW kbdclass/mouclass so IOCTL_INTERNAL_*_CONNECT
    # flows downward from kbdclass/mouclass through hydra_input_filter to the port driver.
    foreach ($item in $cleaned) {
        if ((-not $inserted) -and ($item -ieq $ClassDriverName)) {
            $result.Add($FilterName)
            $inserted = $true
        }
        $result.Add($item)
    }

    if (-not $inserted) {
        $result.Add($FilterName)
    }

    return @($result)
}

if (-not $DryRun) {
    if (-not (Test-IsAdministrator)) {
        throw 'install-drivers.ps1 requires an elevated Administrator PowerShell session (or pass -DryRun).'
    }
}

$driversRoot = Split-Path -Parent $PSScriptRoot
$preflightScript = Join-Path $PSScriptRoot 'driver-preflight.ps1'
$audit = (& $preflightScript -Json) | ConvertFrom-Json

if ((-not $DryRun) -and (-not $Force)) {
    if (-not $audit.security.code_integrity.test_signing_enabled) {
        throw 'Test Signing is disabled. Enable testsigning (bcdedit /set testsigning on) or pass -Force for production/WHQL-signed packages.'
    }
    if ($audit.security.code_integrity.hvci_active) {
        throw 'HVCI (Memory Integrity) is active and blocks test-signed drivers. Disable HVCI or pass -Force for WHQL-signed packages.'
    }
}

$buildBase = Join-Path $driversRoot ("build\{0}\{1}" -f $Platform, $Configuration)
$inputInf  = Join-Path $buildBase 'hydra_input_filter\hydra_input_filter.inf'
$vdispInf  = Join-Path $buildBase 'hydra_vdisplay\hydra_vdisplay.inf'
$netInf    = Join-Path $buildBase 'hydra_net_wfp\hydra_net_wfp.inf'

$origKbdFilters = Get-UpperFiltersValue -RegPath $KbdClassKey
$origMouFilters = Get-UpperFiltersValue -RegPath $MouClassKey
$newKbdFilters  = Insert-FilterBeforeClassDriver -CurrentFilters $origKbdFilters -FilterName 'hydra_input_filter' -ClassDriverName 'kbdclass'
$newMouFilters  = Insert-FilterBeforeClassDriver -CurrentFilters $origMouFilters -FilterName 'hydra_input_filter' -ClassDriverName 'mouclass'

if ($DryRun) {
    Write-Host '=== DRY RUN: HydraDesk Driver Installation Plan ===' -ForegroundColor Cyan
    Write-Host ("Build Base:      {0}" -f $buildBase)
    Write-Host ("Input Filter:    {0} (exists={1})" -f $inputInf, (Test-Path -LiteralPath $inputInf))
    Write-Host ("  Kbd UpperFilters: [{0}] -> [{1}]" -f ($origKbdFilters -join ', '), ($newKbdFilters -join ', '))
    Write-Host ("  Mou UpperFilters: [{0}] -> [{1}]" -f ($origMouFilters -join ', '), ($newMouFilters -join ', '))
    Write-Host ("Virtual Display: {0} (exists={1})" -f $vdispInf, (Test-Path -LiteralPath $vdispInf))
    Write-Host ("Network WFP:     {0} (exists={1})" -f $netInf, (Test-Path -LiteralPath $netInf))
    exit 0
}

# Create transactional registry backup before any system modification
$backupDir = Join-Path $env:ProgramData 'HydraDesk\driver-backups'
if (-not (Test-Path -LiteralPath $backupDir)) {
    New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
}
$backupFile = Join-Path $backupDir ("upperfilters-backup-{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
$backupPayload = [ordered]@{
    timestamp_utc   = (Get-Date).ToUniversalTime().ToString('o')
    kbd_class_key   = $KbdClassKey
    mou_class_key   = $MouClassKey
    kbd_upperfilters = $origKbdFilters
    mou_upperfilters = $origMouFilters
}
$backupPayload | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $backupFile -Encoding UTF8
Write-Host ("Saved UpperFilters backup to: {0}" -f $backupFile) -ForegroundColor Green

$upperFiltersModified = $false

try {
    if (-not $SkipInputFilter) {
        if (-not (Test-Path -LiteralPath $inputInf)) {
            throw "Built hydra_input_filter package not found: $inputInf. Run build-drivers.ps1 first."
        }
        Write-Host 'Installing hydra_input_filter service via DefaultInstall INF...' -ForegroundColor Cyan
        & rundll32.exe syssetup,SetupInfObjectInstallAction DefaultInstall 128 $inputInf
        if ($LASTEXITCODE -ne 0) {
            throw "INF installation failed for hydra_input_filter (exit code $LASTEXITCODE)."
        }
        if (-not (Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\hydra_input_filter')) {
            throw 'hydra_input_filter service key was not created; aborting UpperFilters registration to keep input stack safe.'
        }

        Set-UpperFiltersValue -RegPath $KbdClassKey -Values $newKbdFilters
        Set-UpperFiltersValue -RegPath $MouClassKey -Values $newMouFilters
        $upperFiltersModified = $true
        Write-Host 'Updated Keyboard & Mouse UpperFilters safely.' -ForegroundColor Green
    }

    if (-not $SkipVDisplay) {
        if (-not (Test-Path -LiteralPath $vdispInf)) {
            throw "Built hydra_vdisplay package not found: $vdispInf. Run build-drivers.ps1 first."
        }
        Write-Host 'Staging hydra_vdisplay driver package into Windows Driver Store...' -ForegroundColor Cyan
        & pnputil.exe /add-driver $vdispInf /install
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 259 -and $LASTEXITCODE -ne 3010) {
            throw "pnputil failed for hydra_vdisplay (exit code $LASTEXITCODE)."
        }

        $devcon = Get-Command devcon.exe -ErrorAction SilentlyContinue
        if ($devcon) {
            $existingDev = & $devcon.Source find 'Root\HydraVDisplay' 2>$null
            if (-not ($existingDev -match 'Root\\HydraVDisplay')) {
                Write-Host 'Creating root-enumerated Root\HydraVDisplay device via devcon...' -ForegroundColor Cyan
                & $devcon.Source install $vdispInf 'Root\HydraVDisplay'
                if ($LASTEXITCODE -ne 0) {
                    throw "devcon install failed for Root\HydraVDisplay (exit code $LASTEXITCODE)."
                }
            }
        } else {
            Write-Warning 'devcon.exe not in PATH; driver staged in Driver Store. Run "devcon install hydra_vdisplay.inf Root\HydraVDisplay" or Device Manager -> Add Legacy Hardware to instantiate the virtual display adapter.'
        }
    }

    if (-not $SkipNetWfp) {
        if (-not (Test-Path -LiteralPath $netInf)) {
            throw "Built hydra_net_wfp package not found: $netInf. Run build-drivers.ps1 first."
        }
        Write-Host 'Installing hydra_net_wfp callout driver...' -ForegroundColor Cyan
        & rundll32.exe syssetup,SetupInfObjectInstallAction DefaultInstall 128 $netInf
        if ($LASTEXITCODE -ne 0) {
            throw "INF installation failed for hydra_net_wfp (exit code $LASTEXITCODE)."
        }
        & sc.exe start hydra_net_wfp | Out-Null
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 1056) {
            throw "Failed to start hydra_net_wfp service (sc exit code $LASTEXITCODE)."
        }
        Write-Host 'Started hydra_net_wfp service cleanly.' -ForegroundColor Green
    }

    Write-Host "`nHydraDesk Control driver suite installed successfully. A reboot is required to attach hydra_input_filter to active keyboards/mice." -ForegroundColor Green
} catch {
    Write-Warning ("Installation failed: {0}" -f $_.Exception.Message)
    if ($upperFiltersModified) {
        Write-Warning 'Rolling back Keyboard & Mouse UpperFilters from snapshot...'
        try {
            Set-UpperFiltersValue -RegPath $KbdClassKey -Values $origKbdFilters
            Set-UpperFiltersValue -RegPath $MouClassKey -Values $origMouFilters
            Write-Host 'Rollback of UpperFilters succeeded.' -ForegroundColor Yellow
        } catch {
            Write-Error ("CRITICAL: Failed to roll back UpperFilters! Restore manually from {0}: {1}" -f $backupFile, $_.Exception.Message)
        }
    }
    throw
}

exit 0
