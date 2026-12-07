<#
.SYNOPSIS
    Read-only preflight audit for the HydraDesk Control Windows Kernel Driver Suite.
.DESCRIPTION
    Inspects Windows OS version, Admin elevation, Firmware type, Code Integrity,
    Test Signing, Secure Boot, HVCI (Memory Integrity), Visual Studio / MSBuild,
    WDK 10 headers, signtool/inf2cat, test signing certificates, and installed
    HydraDesk driver services & device symlinks. Performs ZERO system modifications.
.PARAMETER Json
    Emit structured JSON output suitable for engine/CLI/diagnostics integration.
#>
[CmdletBinding()]
param(
    [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Native Win32/NT helpers for read-only Code Integrity, Firmware, and DosDevice queries
if (-not ([System.Management.Automation.PSTypeName]'HydraPreflightNative').Type) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class HydraPreflightNative {
    [StructLayout(LayoutKind.Sequential)]
    public struct SYSTEM_CODEINTEGRITY_INFORMATION {
        public uint Length;
        public uint CodeIntegrityOptions;
    }

    [DllImport("ntdll.dll")]
    public static extern int NtQuerySystemInformation(
        int SystemInformationClass,
        ref SYSTEM_CODEINTEGRITY_INFORMATION SystemInformation,
        uint SystemInformationLength,
        out uint ReturnLength
    );

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool GetFirmwareType(out uint FirmwareType);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern uint QueryDosDeviceW(
        string lpDeviceName,
        StringBuilder lpTargetPath,
        uint ucchMax
    );

    public static bool TryGetCodeIntegrityOptions(out uint options, out int ntStatus) {
        SYSTEM_CODEINTEGRITY_INFORMATION info = new SYSTEM_CODEINTEGRITY_INFORMATION();
        info.Length = (uint)Marshal.SizeOf(typeof(SYSTEM_CODEINTEGRITY_INFORMATION));
        uint retLen = 0;
        ntStatus = NtQuerySystemInformation(103, ref info, info.Length, out retLen);
        options = info.CodeIntegrityOptions;
        return ntStatus == 0;
    }

    public static string GetFirmwareName() {
        uint fw = 0;
        try {
            if (GetFirmwareType(out fw)) {
                if (fw == 1) return "BIOS";
                if (fw == 2) return "UEFI";
            }
        } catch { }
        return "Unknown";
    }

    public static bool DosDeviceExists(string deviceName) {
        StringBuilder sb = new StringBuilder(512);
        uint res = QueryDosDeviceW(deviceName, sb, (uint)sb.Capacity);
        return res > 0;
    }
}
"@
}

function Test-IsAdmin {
    try {
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $principal = New-Object Security.Principal.WindowsPrincipal($identity)
        return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        return $false
    }
}

function Get-SecureBootInfo {
    $result = [ordered]@{
        state  = 'unknown'
        source = 'registry'
        detail = ''
    }

    $regPath = 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State'
    if (Test-Path -LiteralPath $regPath) {
        try {
            $props = Get-ItemProperty -LiteralPath $regPath -ErrorAction Stop
            if ($null -ne $props.UEFISecureBootEnabled) {
                if ([int]$props.UEFISecureBootEnabled -eq 1) {
                    $result.state = 'enabled'
                } else {
                    $result.state = 'disabled'
                }
                $result.source = 'registry'
                $result.detail = "UEFISecureBootEnabled=$($props.UEFISecureBootEnabled)"
                return $result
            }
        } catch {
            $result.detail = $_.Exception.Message
        }
    }

    try {
        $sb = Confirm-SecureBootUEFI -ErrorAction Stop
        $result.state = if ($sb) { 'enabled' } else { 'disabled' }
        $result.source = 'Confirm-SecureBootUEFI'
        $result.detail = "Confirm-SecureBootUEFI=$sb"
    } catch {
        $msg = $_.Exception.Message
        if ($msg -match 'not supported|Cmdlet not supported') {
            $result.state = 'unsupported'
        } elseif ($msg -match 'Access is denied|privilege|elevated|denied') {
            $result.state = 'unknown_requires_admin'
        } else {
            $result.state = 'unavailable'
        }
        $result.source = 'Confirm-SecureBootUEFI'
        $result.detail = $msg
    }

    return $result
}

function Get-CodeIntegrityInfo {
    $opts = [uint32]0
    $status = 0
    $ok = [HydraPreflightNative]::TryGetCodeIntegrityOptions([ref]$opts, [ref]$status)

    $hvciRegEnabled = $false
    $hvciPath = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity'
    if (Test-Path -LiteralPath $hvciPath) {
        try {
            $hvciProps = Get-ItemProperty -LiteralPath $hvciPath -ErrorAction Stop
            if ($null -ne $hvciProps.Enabled -and [int]$hvciProps.Enabled -ne 0) {
                $hvciRegEnabled = $true
            }
        } catch { }
    }

    $kmcsEnabled = $ok -and (($opts -band 0x00000001) -ne 0)
    $testSigning = $ok -and (($opts -band 0x00000002) -ne 0)
    $umciEnabled = $ok -and (($opts -band 0x00000004) -ne 0)
    $debugMode   = $ok -and (($opts -band 0x00000080) -ne 0)
    $hvciActive  = $ok -and (($opts -band 0x00000400) -ne 0)

    return [ordered]@{
        query_ok              = $ok
        nt_status             = ('0x{0:X8}' -f ($status -band 0xFFFFFFFF))
        options_hex           = ('0x{0:X8}' -f $opts)
        kmcs_enabled          = $kmcsEnabled
        test_signing_enabled  = $testSigning
        umci_enabled          = $umciEnabled
        kernel_debug_enabled  = $debugMode
        hvci_active           = ($hvciActive -or $hvciRegEnabled)
        hvci_registry_enabled = $hvciRegEnabled
    }
}

function Find-VisualStudioAndMSBuild {
    $vswhereCandidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'),
        (Join-Path $env:ProgramFiles 'Microsoft Visual Studio\Installer\vswhere.exe')
    )

    $vswhere = $vswhereCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
    if (-not $vswhere) {
        $vswhere = $null
    }
    $vsPath = $null
    $msbuildPath = $null

    if ($vswhere) {
        try {
            $found = & $vswhere -latest -products * -requires Microsoft.Component.MSBuild -property installationPath 2>$null
            if ($found) {
                $vsPath = ($found | Select-Object -First 1).Trim()
                $ms = & $vswhere -latest -products * -requires Microsoft.Component.MSBuild -find 'MSBuild\**\Bin\MSBuild.exe' 2>$null
                if ($ms) {
                    $msbuildPath = ($ms | Select-Object -First 1).Trim()
                }
            }
        } catch { }
    }

    if (-not $msbuildPath) {
        $cmd = Get-Command msbuild.exe -ErrorAction SilentlyContinue
        if ($cmd) {
            $msbuildPath = $cmd.Source
        }
    }

    return [ordered]@{
        vswhere_path = $vswhere
        vs_path      = $vsPath
        msbuild_path = $msbuildPath
        installed    = [bool]($msbuildPath -and (Test-Path -LiteralPath $msbuildPath))
    }
}

function Find-WdkTools {
    $kitsRoot = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10'
    $wdkInstalled = $false
    $wdkVersion = $null
    $kmHeader = $null
    $iddcxHeader = $null
    $wfpHeader = $null
    $signtoolPath = $null
    $inf2catPath = $null

    if (Test-Path -LiteralPath $kitsRoot) {
        $incDir = Join-Path $kitsRoot 'Include'
        if (Test-Path -LiteralPath $incDir) {
            $verDirs = Get-ChildItem -LiteralPath $incDir -Directory -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending
            foreach ($d in $verDirs) {
                $ntddk = Join-Path $d.FullName 'km\ntddk.h'
                if (Test-Path -LiteralPath $ntddk) {
                    $wdkInstalled = $true
                    $wdkVersion = $d.Name
                    $kmHeader = $ntddk
                    $fwpsk = Join-Path $d.FullName 'km\fwpsk.h'
                    if (Test-Path -LiteralPath $fwpsk) { $wfpHeader = $fwpsk }
                    break
                }
            }
            $iddCandidates = Get-ChildItem -Path (Join-Path $incDir 'umdf\iddcx\*\iddcx.h') -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending
            if ($iddCandidates) {
                $iddcxHeader = ($iddCandidates | Select-Object -First 1).FullName
            }
        }

        $binDir = Join-Path $kitsRoot 'bin'
        if (Test-Path -LiteralPath $binDir) {
            $st = Get-ChildItem -Path (Join-Path $binDir '*\x64\signtool.exe') -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | Select-Object -First 1
            if ($st) { $signtoolPath = $st.FullName }

            $i2c = Get-ChildItem -Path (Join-Path $binDir '*\x86\inf2cat.exe') -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | Select-Object -First 1
            if (-not $i2c) {
                $i2c = Get-ChildItem -Path (Join-Path $binDir 'x86\inf2cat.exe') -ErrorAction SilentlyContinue |
                    Select-Object -First 1
            }
            if ($i2c) { $inf2catPath = $i2c.FullName }
        }
    }

    if (-not $signtoolPath) {
        $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
        if ($cmd) { $signtoolPath = $cmd.Source }
    }
    if (-not $inf2catPath) {
        $cmd = Get-Command inf2cat.exe -ErrorAction SilentlyContinue
        if ($cmd) { $inf2catPath = $cmd.Source }
    }

    return [ordered]@{
        kits_root     = $kitsRoot
        wdk_installed = $wdkInstalled
        wdk_version   = $wdkVersion
        km_header     = $kmHeader
        iddcx_header  = $iddcxHeader
        wfp_header    = $wfpHeader
        signtool_path = $signtoolPath
        inf2cat_path  = $inf2catPath
    }
}

function Get-TestCertInfo {
    $subject = 'CN=HydraDesk Control Test Driver Cert'
    $inMy = $false
    $inRoot = $false
    $inTrustedPub = $false
    $thumbprint = $null

    try {
        $cMy = Get-ChildItem -Path 'Cert:\LocalMachine\My' -ErrorAction SilentlyContinue |
            Where-Object { $_.Subject -eq $subject } | Select-Object -First 1
        if ($cMy) {
            $inMy = $true
            $thumbprint = $cMy.Thumbprint
        }
    } catch { }

    try {
        $cRoot = Get-ChildItem -Path 'Cert:\LocalMachine\Root' -ErrorAction SilentlyContinue |
            Where-Object { $_.Subject -eq $subject } | Select-Object -First 1
        if ($cRoot) { $inRoot = $true }
    } catch { }

    try {
        $cPub = Get-ChildItem -Path 'Cert:\LocalMachine\TrustedPublisher' -ErrorAction SilentlyContinue |
            Where-Object { $_.Subject -eq $subject } | Select-Object -First 1
        if ($cPub) { $inTrustedPub = $true }
    } catch { }

    return [ordered]@{
        subject            = $subject
        present_in_my      = $inMy
        trusted_root       = $inRoot
        trusted_publisher  = $inTrustedPub
        thumbprint         = $thumbprint
    }
}

function Get-DriverEntryStatus {
    param(
        [string]$ServiceName,
        [string]$DosDeviceName
    )

    $svcPath = "HKLM:\SYSTEM\CurrentControlSet\Services\$ServiceName"
    $svcExists = Test-Path -LiteralPath $svcPath
    $svcState = 'not_installed'
    $imagePath = $null

    if ($svcExists) {
        try {
            $props = Get-ItemProperty -LiteralPath $svcPath -ErrorAction Stop
            if ($props.PSObject.Properties['ImagePath']) {
                $imagePath = [string]$props.ImagePath
            }
        } catch { }

        $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        if ($svc) {
            $svcState = $svc.Status.ToString().ToLowerInvariant()
        } else {
            $svcState = 'registered'
        }
    }

    $symlinkPresent = [HydraPreflightNative]::DosDeviceExists($DosDeviceName)

    return [ordered]@{
        service_name      = $ServiceName
        service_installed = $svcExists
        service_state     = $svcState
        image_path        = $imagePath
        dos_device        = "\\.\$DosDeviceName"
        device_active     = $symlinkPresent
    }
}

function Get-ClassUpperFilters {
    param([string]$ClassGuid)
    $path = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\$ClassGuid"
    if (-not (Test-Path -LiteralPath $path)) {
        return @()
    }
    try {
        $props = Get-ItemProperty -LiteralPath $path -ErrorAction Stop
        if ($props.PSObject.Properties['UpperFilters'] -and $null -ne $props.UpperFilters) {
            return @($props.UpperFilters)
        }
    } catch { }
    return @()
}

# Collect all read-only audit sections
$osReg = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue
$startOptions = ''
try {
    $ctrlProps = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control' -ErrorAction Stop
    if ($ctrlProps.PSObject.Properties['SystemStartOptions']) {
        $startOptions = [string]$ctrlProps.SystemStartOptions
    }
} catch { }

$isAdmin = Test-IsAdmin
$firmware = [HydraPreflightNative]::GetFirmwareName()
$secureBoot = Get-SecureBootInfo
$codeIntegrity = Get-CodeIntegrityInfo
$vsInfo = Find-VisualStudioAndMSBuild
$wdkInfo = Find-WdkTools
$certInfo = Get-TestCertInfo

$kbdFilters = Get-ClassUpperFilters '{4D36E96B-E325-11CE-BFC1-08002BE10318}'
$mouFilters = Get-ClassUpperFilters '{4D36E96F-E325-11CE-BFC1-08002BE10318}'

$drvInput = Get-DriverEntryStatus -ServiceName 'hydra_input_filter' -DosDeviceName 'HydraInputFilter'
$drvInput['kbd_upper_filter_registered'] = ($kbdFilters -contains 'hydra_input_filter')
$drvInput['mou_upper_filter_registered'] = ($mouFilters -contains 'hydra_input_filter')

$drvVDisp = Get-DriverEntryStatus -ServiceName 'hydra_vdisplay' -DosDeviceName 'HydraVDisplay'
$drvNet   = Get-DriverEntryStatus -ServiceName 'hydra_net_wfp' -DosDeviceName 'HydraNetWfp'

$warnings = New-Object System.Collections.Generic.List[string]
if (-not $isAdmin) {
    $warnings.Add('Shell is not elevated; driver installation and test-signing configuration require Administrator privileges.')
}
if (-not $vsInfo.installed) {
    $warnings.Add('Visual Studio / MSBuild not found locally; install Visual Studio 2022 + Desktop C++ workload to compile drivers.')
}
if (-not $wdkInfo.wdk_installed) {
    $warnings.Add('Windows Driver Kit (WDK 10) headers not found; install WDK 10 to compile kernel/UMDF drivers.')
}
if (-not $codeIntegrity.test_signing_enabled) {
    $warnings.Add('Windows Test Signing is disabled; test-signed kernel drivers require bcdedit /set testsigning on (or EV/WHQL signature).')
}
if ($codeIntegrity.hvci_active) {
    $warnings.Add('Memory Integrity (HVCI) is active; test-signed drivers cannot load until HVCI is disabled or drivers are WHQL-signed.')
}
if ($secureBoot.state -eq 'enabled') {
    $warnings.Add('UEFI Secure Boot is enabled; test signing cannot be enabled while Secure Boot is active.')
}

$canBuild = [bool]($vsInfo.installed -and $wdkInfo.wdk_installed)
$canInstallTestSigned = [bool]($isAdmin -and $codeIntegrity.test_signing_enabled -and (-not $codeIntegrity.hvci_active) -and ($secureBoot.state -ne 'enabled'))
$allDriversActive = [bool]($drvInput.device_active -and $drvVDisp.device_active -and $drvNet.device_active)
$recommendedMode = if ($allDriversActive) { 'kernel' } else { 'usermode' }

$report = [ordered]@{
    schema_version           = 1
    timestamp_utc            = (Get-Date).ToUniversalTime().ToString('o')
    abi_version              = '0x00010000'
    os                       = [ordered]@{
        product_name         = if ($osReg) { [string]$osReg.ProductName } else { [Environment]::OSVersion.VersionString }
        display_version      = if ($osReg -and $osReg.PSObject.Properties['DisplayVersion']) { [string]$osReg.DisplayVersion } else { '' }
        current_build        = if ($osReg) { [string]$osReg.CurrentBuild } else { '' }
        ubr                  = if ($osReg -and $osReg.PSObject.Properties['UBR']) { [int]$osReg.UBR } else { 0 }
        architecture         = $env:PROCESSOR_ARCHITECTURE
        firmware             = $firmware
        system_start_options = $startOptions.Trim()
        is_admin             = $isAdmin
    }
    security                 = [ordered]@{
        secure_boot          = $secureBoot
        code_integrity       = $codeIntegrity
    }
    toolchain                = [ordered]@{
        visual_studio        = $vsInfo
        wdk                  = $wdkInfo
        test_certificate     = $certInfo
        can_build_drivers    = $canBuild
    }
    drivers                  = [ordered]@{
        hydra_input_filter   = $drvInput
        hydra_vdisplay       = $drvVDisp
        hydra_net_wfp        = $drvNet
    }
    summary                  = [ordered]@{
        can_build_drivers        = $canBuild
        can_install_test_signed  = $canInstallTestSigned
        all_drivers_active       = $allDriversActive
        recommended_runtime_mode = $recommendedMode
        warnings                 = @($warnings)
    }
}

if ($Json) {
    $report | ConvertTo-Json -Depth 8
} else {
    Write-Host '=== HydraDesk Control Driver Preflight Audit ===' -ForegroundColor Cyan
    Write-Host ("OS:                {0} (Build {1}.{2}, {3}, {4})" -f $report.os.product_name, $report.os.current_build, $report.os.ubr, $report.os.architecture, $report.os.firmware)
    Write-Host ("Elevated Admin:    {0}" -f $report.os.is_admin)
    Write-Host ("Secure Boot:       {0} ({1})" -f $report.security.secure_boot.state, $report.security.secure_boot.source)
    Write-Host ("Code Integrity:    {0} (KMCS={1}, TestSigning={2}, HVCI={3})" -f $report.security.code_integrity.options_hex, $report.security.code_integrity.kmcs_enabled, $report.security.code_integrity.test_signing_enabled, $report.security.code_integrity.hvci_active)
    Write-Host ("Visual Studio/MSB: {0} ({1})" -f $report.toolchain.visual_studio.installed, $(if ($report.toolchain.visual_studio.msbuild_path) { $report.toolchain.visual_studio.msbuild_path } else { 'not found' }))
    Write-Host ("WDK 10:            {0} ({1})" -f $report.toolchain.wdk.wdk_installed, $(if ($report.toolchain.wdk.wdk_version) { $report.toolchain.wdk.wdk_version } else { 'not found' }))
    Write-Host ("SignTool / Inf2Cat:{0} / {1}" -f $(if ($report.toolchain.wdk.signtool_path) { 'found' } else { 'missing' }), $(if ($report.toolchain.wdk.inf2cat_path) { 'found' } else { 'missing' }))
    Write-Host ("Drivers Active:    input={0}, vdisplay={1}, net_wfp={2}" -f $drvInput.device_active, $drvVDisp.device_active, $drvNet.device_active)
    Write-Host ("Recommended Mode:  {0}" -f $report.summary.recommended_runtime_mode)
    if ($warnings.Count -gt 0) {
        Write-Host "`nWarnings:" -ForegroundColor Yellow
        foreach ($w in $warnings) {
            Write-Host ("  - {0}" -f $w) -ForegroundColor Yellow
        }
    }
}

exit 0
