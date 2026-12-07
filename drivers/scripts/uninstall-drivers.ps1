<#
.SYNOPSIS
    Cleanly uninstalls all HydraDesk Control kernel/UMDF drivers and restores class filters.
.DESCRIPTION
    Requires Administrator privileges (unless -DryRun is specified).
    Safely strips hydra_input_filter from Keyboard & Mouse UpperFilters without
    touching kbdclass or mouclass, stops & deletes driver services, removes the
    Root\HydraVDisplay virtual device, and purges staged OEM INF packages.
#>
[CmdletBinding()]
param(
    [string]$RestoreBackupPath = '',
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

function Remove-FilterSafely {
    param(
        [string[]]$CurrentFilters,
        [string]$FilterName,
        [string]$RequiredClassDriver
    )
    $updated = @($CurrentFilters | Where-Object { $_ -and ($_ -ine $FilterName) })
    # Safety invariant: never leave Keyboard or Mouse class without kbdclass/mouclass
    if (-not ($updated -contains $RequiredClassDriver)) {
        $updated = @($updated + $RequiredClassDriver)
    }
    return $updated
}

if (-not $DryRun) {
    if (-not (Test-IsAdministrator)) {
        throw 'uninstall-drivers.ps1 requires an elevated Administrator PowerShell session (or pass -DryRun).'
    }
}

$curKbd = Get-UpperFiltersValue -RegPath $KbdClassKey
$curMou = Get-UpperFiltersValue -RegPath $MouClassKey

if ($RestoreBackupPath) {
    if (-not (Test-Path -LiteralPath $RestoreBackupPath)) {
        throw "Backup file not found: $RestoreBackupPath"
    }
    $backup = Get-Content -LiteralPath $RestoreBackupPath -Raw | ConvertFrom-Json
    $targetKbd = @($backup.kbd_upperfilters)
    $targetMou = @($backup.mou_upperfilters)
} else {
    $targetKbd = Remove-FilterSafely -CurrentFilters $curKbd -FilterName 'hydra_input_filter' -RequiredClassDriver 'kbdclass'
    $targetMou = Remove-FilterSafely -CurrentFilters $curMou -FilterName 'hydra_input_filter' -RequiredClassDriver 'mouclass'
}

if ($DryRun) {
    Write-Host '=== DRY RUN: HydraDesk Driver Uninstall Plan ===' -ForegroundColor Cyan
    Write-Host ("Kbd UpperFilters: [{0}] -> [{1}]" -f ($curKbd -join ', '), ($targetKbd -join ', '))
    Write-Host ("Mou UpperFilters: [{0}] -> [{1}]" -f ($curMou -join ', '), ($targetMou -join ', '))
    Write-Host 'Services to stop/delete: hydra_net_wfp, hydra_input_filter'
    Write-Host 'Root device to remove:   Root\HydraVDisplay'
    Write-Host 'OEM INF cleanup:         hydra_input_filter.inf, hydra_vdisplay.inf, hydra_net_wfp.inf'
    exit 0
}

# 1. Restore Keyboard and Mouse UpperFilters FIRST (critical boot safety)
Write-Host 'Restoring Keyboard & Mouse UpperFilters...' -ForegroundColor Cyan
Set-ItemProperty -LiteralPath $KbdClassKey -Name 'UpperFilters' -Value $targetKbd -Type MultiString
Set-ItemProperty -LiteralPath $MouClassKey -Name 'UpperFilters' -Value $targetMou -Type MultiString

# 2. Stop and delete WFP & Input Filter kernel services
foreach ($svcName in @('hydra_net_wfp', 'hydra_input_filter')) {
    if (Test-Path -LiteralPath "HKLM:\SYSTEM\CurrentControlSet\Services\$svcName") {
        Write-Host ("Stopping and removing service {0}..." -f $svcName) -ForegroundColor Cyan
        & sc.exe stop $svcName 2>$null | Out-Null
        Start-Sleep -Milliseconds 300
        & sc.exe delete $svcName 2>$null | Out-Null
    }
}

# 3. Remove Root\HydraVDisplay PnP instance if present
$devcon = Get-Command devcon.exe -ErrorAction SilentlyContinue
if ($devcon) {
    Write-Host 'Removing Root\HydraVDisplay device instance via devcon...' -ForegroundColor Cyan
    & $devcon.Source remove 'Root\HydraVDisplay' 2>$null | Out-Null
} else {
    try {
        $pnpDevs = Get-PnpDevice -ErrorAction SilentlyContinue |
            Where-Object { $_.InstanceId -like 'ROOT\DISPLAY\*' -and $_.FriendlyName -like '*HydraDesk*' }
        foreach ($d in $pnpDevs) {
            Write-Host ("Removing PnP device {0} via pnputil..." -f $d.InstanceId) -ForegroundColor Cyan
            & pnputil.exe /remove-device $d.InstanceId 2>$null | Out-Null
        }
    } catch { }
}

# 4. Delete staged OEM INF packages matching our driver INFs
$targetInfs = @('hydra_input_filter.inf', 'hydra_vdisplay.inf', 'hydra_net_wfp.inf')
try {
    $enumOut = & pnputil.exe /enum-drivers 2>$null
    $currentOem = $null
    foreach ($line in $enumOut) {
        if ($line -match 'Published Name\s*:\s*(oem\d+\.inf)') {
            $currentOem = $Matches[1]
        } elseif ($currentOem -and ($line -match 'Original Name\s*:\s*(\S+)')) {
            $origName = $Matches[1].ToLowerInvariant()
            if ($targetInfs -contains $origName) {
                Write-Host ("Deleting driver store package {0} ({1})..." -f $currentOem, $origName) -ForegroundColor Cyan
                & pnputil.exe /delete-driver $currentOem /uninstall /force | Out-Null
            }
            $currentOem = $null
        }
    }
} catch {
    Write-Warning ("Could not enumerate/delete Driver Store OEM packages: {0}" -f $_.Exception.Message)
}

Write-Host 'HydraDesk Control driver suite uninstalled cleanly. Reboot recommended to complete filter detachment.' -ForegroundColor Green
exit 0
