<#
.SYNOPSIS
    HydraDesk Control Windows Installer & Uninstaller (PowerShell 5.1 compatible).
.DESCRIPTION
    Supports three installation modes:
      - User      : Non-elevated portable install into %LOCALAPPDATA%\Programs\HydraDesk,
                    Start Menu & Desktop shortcuts, Startup entry for HydraTray.exe,
                    and clean User PATH registration for hydractl.
      - System    : Elevated machine-wide install into %PROGRAMFILES%\HydraDesk,
                    HydraDeskSvc Windows Service registration via service\hydra_service.py,
                    optional Windows tuning, and optional kernel driver installation hook.
      - Uninstall : Cleanly stops daemon, tray, GUI, and Windows service; removes shortcuts,
                    PATH entries, service, and files (preserving config if -KeepConfig is set).
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\installer\HydraSetup.ps1 -Mode User
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\installer\HydraSetup.ps1 -Mode System -SkipDrivers
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\installer\HydraSetup.ps1 -Mode Uninstall -KeepConfig
#>
[CmdletBinding()]
param(
    [ValidateSet('User', 'System', 'Uninstall')]
    [string]$Mode = 'User',

    [string]$InstallDir = '',

    [switch]$SkipDrivers,
    [switch]$SkipShortcuts,
    [switch]$SkipPath,
    [switch]$SkipAutostart,
    [switch]$KeepConfig,
    [switch]$TuneWindows,
    [switch]$CreateRestorePoint,
    [switch]$Silent,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:AppName = 'HydraDesk Control'
$script:AppVersion = '1.0.0'
$script:ServiceName = 'HydraDeskSvc'
$script:InstallerDir = $PSScriptRoot
$script:RepoRoot = Split-Path -Parent $PSScriptRoot

# ---------------------------------------------------------------------------
# Helpers (PowerShell 5.1 safe)
# ---------------------------------------------------------------------------

function Write-Info {
    param([string]$Message)
    if (-not $Silent) {
        Write-Host "[HydraSetup] $Message" -ForegroundColor Cyan
    }
}

function Write-Ok {
    param([string]$Message)
    if (-not $Silent) {
        Write-Host "[HydraSetup] OK: $Message" -ForegroundColor Green
    }
}

function Write-Warn {
    param([string]$Message)
    Write-Host "[HydraSetup] WARN: $Message" -ForegroundColor Yellow
}

function Write-Err {
    param([string]$Message)
    Write-Host "[HydraSetup] ERROR: $Message" -ForegroundColor Red
}

function Join-PathSegments {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Base,
        [Parameter(Mandatory = $true)]
        [string[]]$Segments
    )
    $result = $Base
    foreach ($seg in $Segments) {
        $result = Join-Path -Path $result -ChildPath $seg
    }
    return $result
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Resolve-PythonExecutable {
    if (-not [string]::IsNullOrWhiteSpace($env:HYDRA_PYTHON)) {
        if (Test-Path -LiteralPath $env:HYDRA_PYTHON) {
            return $env:HYDRA_PYTHON
        }
    }
    $pyCmd = Get-Command -Name 'python' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $pyCmd) {
        return $pyCmd.Source
    }
    $py3Cmd = Get-Command -Name 'py' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $py3Cmd) {
        return $py3Cmd.Source
    }
    return $null
}

function Copy-TreeClean {
    param(
        [Parameter(Mandatory = $true)][string]$SourceDir,
        [Parameter(Mandatory = $true)][string]$DestDir,
        [string[]]$ExcludeDirNames = @('__pycache__', 'node_modules', '.git', '.venv', 'venv', 'artifacts', 'obj', 'x64')
    )
    if (-not (Test-Path -LiteralPath $SourceDir)) {
        Write-Warn "Source directory missing, skipping: $SourceDir"
        return
    }
    if ($DryRun) {
        Write-Info "[DryRun] Copy $SourceDir -> $DestDir"
        return
    }
    if (-not (Test-Path -LiteralPath $DestDir)) {
        New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
    }
    $items = Get-ChildItem -LiteralPath $SourceDir -Force
    foreach ($item in $items) {
        if ($item.PSIsContainer) {
            if ($ExcludeDirNames -contains $item.Name) {
                continue
            }
            $childDest = Join-Path -Path $DestDir -ChildPath $item.Name
            Copy-TreeClean -SourceDir $item.FullName -DestDir $childDest -ExcludeDirNames $ExcludeDirNames
        }
        else {
            if ($item.Extension -eq '.pyc' -or $item.Extension -eq '.pyo') {
                continue
            }
            $fileDest = Join-Path -Path $DestDir -ChildPath $item.Name
            Copy-Item -LiteralPath $item.FullName -Destination $fileDest -Force
        }
    }
}

function New-ShortcutFile {
    param(
        [Parameter(Mandatory = $true)][string]$ShortcutPath,
        [Parameter(Mandatory = $true)][string]$TargetPath,
        [string]$Arguments = '',
        [string]$WorkingDirectory = '',
        [string]$Description = '',
        [string]$IconLocation = ''
    )
    if ($DryRun) {
        Write-Info "[DryRun] Create shortcut: $ShortcutPath -> $TargetPath $Arguments"
        return
    }
    $parent = Split-Path -Parent $ShortcutPath
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($ShortcutPath)
    $lnk.TargetPath = $TargetPath
    if (-not [string]::IsNullOrEmpty($Arguments)) {
        $lnk.Arguments = $Arguments
    }
    if (-not [string]::IsNullOrEmpty($WorkingDirectory)) {
        $lnk.WorkingDirectory = $WorkingDirectory
    }
    if (-not [string]::IsNullOrEmpty($Description)) {
        $lnk.Description = $Description
    }
    if (-not [string]::IsNullOrEmpty($IconLocation)) {
        $lnk.IconLocation = $IconLocation
    }
    $lnk.Save()
}

function Broadcast-EnvironmentChange {
    try {
        $sig = @'
[DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Auto)]
public static extern IntPtr SendMessageTimeout(
    IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam,
    uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);
'@
        if (-not ('HydraWin32EnvBroadcast' -as [type])) {
            Add-Type -MemberDefinition $sig -Name 'HydraWin32EnvBroadcast' -Namespace 'HydraSetup' | Out-Null
        }
        $result = [UIntPtr]::Zero
        [HydraSetup.HydraWin32EnvBroadcast]::SendMessageTimeout(
            [IntPtr]0xffff, 0x001A, [UIntPtr]::Zero, 'Environment', 0x0002, 2000, [ref]$result
        ) | Out-Null
    }
    catch {
        # Best effort only; new shells still pick up registry PATH
    }
}

function Add-ToEnvironmentPath {
    param(
        [Parameter(Mandatory = $true)][string]$Entry,
        [ValidateSet('User', 'Machine')][string]$Scope = 'User'
    )
    $normalized = $Entry.Trim().TrimEnd('\')
    $current = [Environment]::GetEnvironmentVariable('Path', $Scope)
    if ($null -eq $current) {
        $current = ''
    }
    $parts = @()
    foreach ($p in ($current -split ';')) {
        $trimmed = $p.Trim()
        if (-not [string]::IsNullOrWhiteSpace($trimmed)) {
            $parts += $trimmed
        }
    }
    foreach ($existing in $parts) {
        if ($existing.TrimEnd('\').Equals($normalized, [StringComparison]::OrdinalIgnoreCase)) {
            Write-Info "PATH ($Scope) already contains $normalized"
            return
        }
    }
    if ($DryRun) {
        Write-Info "[DryRun] Add '$normalized' to $Scope PATH"
        return
    }
    $parts += $normalized
    $newPath = ($parts -join ';')
    [Environment]::SetEnvironmentVariable('Path', $newPath, $Scope)
    Broadcast-EnvironmentChange
    Write-Ok "Added '$normalized' to $Scope PATH"
}

function Remove-FromEnvironmentPath {
    param(
        [Parameter(Mandatory = $true)][string]$Entry,
        [ValidateSet('User', 'Machine')][string]$Scope = 'User'
    )
    $normalized = $Entry.Trim().TrimEnd('\')
    $current = [Environment]::GetEnvironmentVariable('Path', $Scope)
    if ([string]::IsNullOrWhiteSpace($current)) {
        return
    }
    $kept = @()
    $removed = $false
    foreach ($p in ($current -split ';')) {
        $trimmed = $p.Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed)) {
            continue
        }
        if ($trimmed.TrimEnd('\').Equals($normalized, [StringComparison]::OrdinalIgnoreCase)) {
            $removed = $true
            continue
        }
        $kept += $trimmed
    }
    if ($removed) {
        if ($DryRun) {
            Write-Info "[DryRun] Remove '$normalized' from $Scope PATH"
            return
        }
        [Environment]::SetEnvironmentVariable('Path', ($kept -join ';'), $Scope)
        Broadcast-EnvironmentChange
        Write-Ok "Removed '$normalized' from $Scope PATH"
    }
}

function Ensure-FrontendAndNativeBuilt {
    $distIndex = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'dist', 'index.html')
    if (-not (Test-Path -LiteralPath $distIndex)) {
        $frontendDir = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'frontend')
        $pkgJson = Join-Path -Path $frontendDir -ChildPath 'package.json'
        if (Test-Path -LiteralPath $pkgJson) {
            Write-Info 'ui\dist\index.html not found; building React frontend...'
            if (-not $DryRun) {
                $npmCmd = Get-Command -Name 'npm' -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($null -ne $npmCmd) {
                    Push-Location $frontendDir
                    try {
                        $nodeMods = Join-Path -Path $frontendDir -ChildPath 'node_modules'
                        if (-not (Test-Path -LiteralPath $nodeMods)) {
                            & $npmCmd.Source install
                        }
                        & $npmCmd.Source run build
                    }
                    finally {
                        Pop-Location
                    }
                }
                else {
                    Write-Warn 'npm not found; skipping frontend build.'
                }
            }
        }
    }

    $controlExe = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'bin', 'HydraDesk.exe')
    $trayExe = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'bin', 'HydraTray.exe')
    if ((-not (Test-Path -LiteralPath $controlExe)) -or (-not (Test-Path -LiteralPath $trayExe))) {
        $buildNative = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'build-native.ps1')
        if (Test-Path -LiteralPath $buildNative) {
            Write-Info 'Native binaries missing; compiling HydraDesk.exe & HydraTray.exe...'
            if (-not $DryRun) {
                & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $buildNative
                if ($LASTEXITCODE -ne 0) {
                    Write-Warn "build-native.ps1 exited with code $LASTEXITCODE"
                }
            }
        }
    }
}

function Copy-AppPayload {
    param(
        [Parameter(Mandatory = $true)][string]$TargetRoot,
        [bool]$IncludeDrivers = $false
    )
    Write-Info "Installing application files into $TargetRoot ..."
    if ((-not $DryRun) -and (-not (Test-Path -LiteralPath $TargetRoot))) {
        New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null
    }

    Copy-TreeClean -SourceDir (Join-Path -Path $script:RepoRoot -ChildPath 'engine') -DestDir (Join-Path -Path $TargetRoot -ChildPath 'engine')
    Copy-TreeClean -SourceDir (Join-Path -Path $script:RepoRoot -ChildPath 'service') -DestDir (Join-Path -Path $TargetRoot -ChildPath 'service')
    Copy-TreeClean -SourceDir (Join-Path -Path $script:RepoRoot -ChildPath 'cli') -DestDir (Join-Path -Path $TargetRoot -ChildPath 'cli')

    $uiDistSrc = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'dist')
    $uiDistDst = Join-PathSegments -Base $TargetRoot -Segments @('ui', 'dist')
    if (Test-Path -LiteralPath $uiDistSrc) {
        Copy-TreeClean -SourceDir $uiDistSrc -DestDir $uiDistDst
    }
    else {
        Write-Warn "ui\dist not present at $uiDistSrc"
    }

    $nativeBinSrc = Join-PathSegments -Base $script:RepoRoot -Segments @('ui', 'native', 'bin')
    $nativeBinDst = Join-PathSegments -Base $TargetRoot -Segments @('ui', 'native', 'bin')
    if (Test-Path -LiteralPath $nativeBinSrc) {
        Copy-TreeClean -SourceDir $nativeBinSrc -DestDir $nativeBinDst
    }
    else {
        Write-Warn "ui\native\bin not present at $nativeBinSrc"
    }

    $instDst = Join-Path -Path $TargetRoot -ChildPath 'installer'
    if (-not $DryRun) {
        New-Item -ItemType Directory -Path $instDst -Force | Out-Null
    }
    foreach ($f in @('HydraSetup.ps1', 'start-hydradesk.cmd')) {
        $srcFile = Join-Path -Path $script:InstallerDir -ChildPath $f
        if (Test-Path -LiteralPath $srcFile) {
            if (-not $DryRun) {
                Copy-Item -LiteralPath $srcFile -Destination (Join-Path -Path $instDst -ChildPath $f) -Force
            }
        }
    }
    $startCmdSrc = Join-Path -Path $script:InstallerDir -ChildPath 'start-hydradesk.cmd'
    if ((Test-Path -LiteralPath $startCmdSrc) -and (-not $DryRun)) {
        Copy-Item -LiteralPath $startCmdSrc -Destination (Join-Path -Path $TargetRoot -ChildPath 'start-hydradesk.cmd') -Force
    }

    foreach ($topFile in @('pyproject.toml', 'README.md')) {
        $srcFile = Join-Path -Path $script:RepoRoot -ChildPath $topFile
        if ((Test-Path -LiteralPath $srcFile) -and (-not $DryRun)) {
            Copy-Item -LiteralPath $srcFile -Destination (Join-Path -Path $TargetRoot -ChildPath $topFile) -Force
        }
    }

    # Include driver preflight (and full drivers directory in System mode)
    if ($IncludeDrivers) {
        Copy-TreeClean -SourceDir (Join-Path -Path $script:RepoRoot -ChildPath 'drivers') -DestDir (Join-Path -Path $TargetRoot -ChildPath 'drivers')
    }
    else {
        $pfSrc = Join-PathSegments -Base $script:RepoRoot -Segments @('drivers', 'scripts', 'driver-preflight.ps1')
        if (Test-Path -LiteralPath $pfSrc) {
            $pfDstDir = Join-PathSegments -Base $TargetRoot -Segments @('drivers', 'scripts')
            if (-not $DryRun) {
                New-Item -ItemType Directory -Path $pfDstDir -Force | Out-Null
                Copy-Item -LiteralPath $pfSrc -Destination (Join-Path -Path $pfDstDir -ChildPath 'driver-preflight.ps1') -Force
            }
        }
    }
}

function Stop-RunningHydraProcesses {
    Write-Info 'Stopping running HydraDesk Control processes...'
    if ($DryRun) {
        Write-Info '[DryRun] Would stop HydraTray, HydraDesk, daemon, and HydraDeskSvc'
        return
    }

    # Stop GUI and Tray executables
    foreach ($procName in @('HydraTray', 'HydraDesk')) {
        $procs = Get-Process -Name $procName -ErrorAction SilentlyContinue
        foreach ($p in $procs) {
            try {
                Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
                Write-Info "Stopped $procName (PID $($p.Id))"
            }
            catch {
                # Ignore already exited
            }
        }
    }

    # Stop user-mode daemon via runtime.json PID
    $dataDirs = @(
        (Join-Path -Path $env:LOCALAPPDATA -ChildPath 'HydraDesk'),
        (Join-Path -Path $env:ProgramData -ChildPath 'HydraDesk')
    )
    foreach ($ddir in $dataDirs) {
        $rtPath = Join-Path -Path $ddir -ChildPath 'runtime.json'
        if (Test-Path -LiteralPath $rtPath) {
            try {
                $rt = Get-Content -LiteralPath $rtPath -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($null -ne $rt -and $null -ne $rt.PSObject.Properties['pid']) {
                    $daemonPid = [int]$rt.pid
                    if ($daemonPid -gt 0) {
                        $dp = Get-Process -Id $daemonPid -ErrorAction SilentlyContinue
                        if ($null -ne $dp) {
                            Stop-Process -Id $daemonPid -Force -ErrorAction SilentlyContinue
                            Write-Info "Stopped HydraDesk daemon (PID $daemonPid)"
                        }
                    }
                }
            }
            catch {
                # Ignore corrupt/stale runtime.json
            }
        }
    }

    # Stop Windows Service if present and elevated
    $svc = Get-Service -Name $script:ServiceName -ErrorAction SilentlyContinue
    if ($null -ne $svc) {
        if (Test-IsAdministrator) {
            if ($svc.Status -ne 'Stopped') {
                try {
                    Stop-Service -Name $script:ServiceName -Force -ErrorAction SilentlyContinue
                    $svc.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(10))
                    Write-Info "Stopped Windows Service $script:ServiceName"
                }
                catch {
                    Write-Warn "Could not gracefully stop $script:ServiceName : $_"
                }
            }
        }
        else {
            Write-Warn "Service $script:ServiceName is installed; run as Administrator to stop/remove it."
        }
    }
}

function Invoke-OptionalWindowsTuning {
    if (-not (Test-IsAdministrator)) {
        Write-Warn 'Skipping Windows tuning (Administrator privileges required).'
        return
    }
    if ($DryRun) {
        Write-Info '[DryRun] Would set High Performance power plan, disable Hiberboot, and add Defender exclusion'
        return
    }
    Write-Info 'Applying HydraDesk-recommended Windows multiseat power & startup settings...'
    try {
        # High Performance power plan
        & powercfg.exe /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c | Out-Null
        # Disable monitor turn-off & standby on AC
        & powercfg.exe /change monitor-timeout-ac 0 | Out-Null
        & powercfg.exe /change standby-timeout-ac 0 | Out-Null
    }
    catch {
        Write-Warn "Power plan update skipped: $_"
    }
    try {
        # Disable Fast Startup (HiberbootEnabled = 0)
        $pwrKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
        if (Test-Path -LiteralPath $pwrKey) {
            Set-ItemProperty -Path $pwrKey -Name 'HiberbootEnabled' -Value 0 -Type DWord -ErrorAction SilentlyContinue
        }
    }
    catch {
        Write-Warn "Fast Startup disable skipped: $_"
    }
    try {
        Add-MpPreference -ExclusionPath $script:ResolvedInstallDir -ErrorAction SilentlyContinue
    }
    catch {
        # Defender module may be unavailable or disabled
    }
}

# ---------------------------------------------------------------------------
# Mode Implementations
# ---------------------------------------------------------------------------

function Install-UserMode {
    param([string]$TargetDir)

    Write-Info "Starting User-Mode installation (non-elevated) -> $TargetDir"
    Ensure-FrontendAndNativeBuilt
    Stop-RunningHydraProcesses
    Copy-AppPayload -TargetRoot $TargetDir -IncludeDrivers:$false

    $controlExe = Join-PathSegments -Base $TargetDir -Segments @('ui', 'native', 'bin', 'HydraDesk.exe')
    $trayExe = Join-PathSegments -Base $TargetDir -Segments @('ui', 'native', 'bin', 'HydraTray.exe')
    $startCmd = Join-Path -Path $TargetDir -ChildPath 'start-hydradesk.cmd'
    $cliDir = Join-Path -Path $TargetDir -ChildPath 'cli'
    $cliCmd = Join-Path -Path $cliDir -ChildPath 'hydractl.cmd'
    $setupPs1 = Join-PathSegments -Base $TargetDir -Segments @('installer', 'HydraSetup.ps1')

    $launchTarget = $startCmd
    if (Test-Path -LiteralPath $controlExe) {
        $launchTarget = $controlExe
    }

    $createdShortcuts = @()
    if (-not $SkipShortcuts) {
        $startMenuDir = Join-PathSegments -Base ([Environment]::GetFolderPath('Programs')) -Segments @('HydraDesk')
        $desktopDir = [Environment]::GetFolderPath('Desktop')

        $smControl = Join-Path -Path $startMenuDir -ChildPath 'HydraDesk Control.lnk'
        New-ShortcutFile -ShortcutPath $smControl -TargetPath $launchTarget -WorkingDirectory $TargetDir -Description 'Пульт HydraDesk / HydraDesk Control'
        $createdShortcuts += $smControl

        if (Test-Path -LiteralPath $trayExe) {
            $smTray = Join-Path -Path $startMenuDir -ChildPath 'HydraDesk Tray.lnk'
            New-ShortcutFile -ShortcutPath $smTray -TargetPath $trayExe -WorkingDirectory $TargetDir -Description 'HydraDesk Control System Tray'
            $createdShortcuts += $smTray
        }

        $smUninst = Join-Path -Path $startMenuDir -ChildPath 'Uninstall HydraDesk Control.lnk'
        New-ShortcutFile `
            -ShortcutPath $smUninst `
            -TargetPath 'powershell.exe' `
            -Arguments "-NoProfile -ExecutionPolicy Bypass -File `"$setupPs1`" -Mode Uninstall" `
            -WorkingDirectory $TargetDir `
            -Description 'Uninstall HydraDesk Control'
        $createdShortcuts += $smUninst

        $deskLnk = Join-Path -Path $desktopDir -ChildPath 'HydraDesk Control.lnk'
        New-ShortcutFile -ShortcutPath $deskLnk -TargetPath $launchTarget -WorkingDirectory $TargetDir -Description 'Пульт HydraDesk / HydraDesk Control'
        $createdShortcuts += $deskLnk
        Write-Ok 'Created Start Menu and Desktop shortcuts'
    }

    if (-not $SkipAutostart) {
        $startupDir = [Environment]::GetFolderPath('Startup')
        if (Test-Path -LiteralPath $trayExe) {
            $startupLnk = Join-Path -Path $startupDir -ChildPath 'HydraTray.lnk'
            New-ShortcutFile -ShortcutPath $startupLnk -TargetPath $trayExe -WorkingDirectory $TargetDir -Description 'HydraDesk Control System Tray'
            $createdShortcuts += $startupLnk
            Write-Ok 'Registered HydraTray.exe in User Startup folder'
        }
        # Register HydraDesk-compatible -autostart logon hook in HKCU Run
        if (-not $DryRun) {
            $runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
            if (Test-Path -LiteralPath $runKey) {
                Set-ItemProperty -Path $runKey -Name 'HydraDeskAutostart' -Value "`"$cliCmd`" -autostart" -ErrorAction SilentlyContinue
            }
        }
    }

    if (-not $SkipPath) {
        Add-ToEnvironmentPath -Entry $cliDir -Scope 'User'
    }

    # Ensure user data directory exists
    $userDataDir = Join-Path -Path $env:LOCALAPPDATA -ChildPath 'HydraDesk'
    if ((-not $DryRun) -and (-not (Test-Path -LiteralPath $userDataDir))) {
        New-Item -ItemType Directory -Path $userDataDir -Force | Out-Null
    }

    # Write install manifest for clean uninstall
    $manifest = [ordered]@{
        app_name    = $script:AppName
        version     = $script:AppVersion
        mode        = 'User'
        install_dir = $TargetDir
        cli_path    = $cliDir
        shortcuts   = $createdShortcuts
        installed_at = (Get-Date).ToUniversalTime().ToString('o')
    }
    if (-not $DryRun) {
        $manifestPath = Join-Path -Path $TargetDir -ChildPath 'install-manifest.json'
        $manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
    }

    Write-Ok "User-Mode installation complete! Launch via '$startCmd' or Desktop shortcut."
}

function Install-SystemMode {
    param([string]$TargetDir)

    if ((-not (Test-IsAdministrator)) -and (-not $DryRun)) {
        Write-Err 'System mode requires Administrator privileges! / Для системной установки требуются права Администратора.'
        Write-Info 'Re-run from an elevated PowerShell window, or use: .\installer\HydraSetup.ps1 -Mode User'
        exit 5
    }

    Write-Info "Starting System-Mode installation (elevated) -> $TargetDir"
    $script:ResolvedInstallDir = $TargetDir

    if ($CreateRestorePoint -and (-not $DryRun)) {
        Write-Info 'Creating Windows System Restore Point...'
        try {
            Checkpoint-Computer -Description "Before HydraDesk Control v$script:AppVersion Install" -RestorePointType 'APPLICATION_INSTALL' -ErrorAction Stop
            Write-Ok 'System Restore Point created'
        }
        catch {
            Write-Warn "System Restore Point could not be created: $_"
        }
    }

    Ensure-FrontendAndNativeBuilt
    Stop-RunningHydraProcesses
    Copy-AppPayload -TargetRoot $TargetDir -IncludeDrivers:$true

    $progDataDir = Join-Path -Path $env:ProgramData -ChildPath 'HydraDesk'
    if ((-not $DryRun) -and (-not (Test-Path -LiteralPath $progDataDir))) {
        New-Item -ItemType Directory -Path $progDataDir -Force | Out-Null
    }

    # Register Windows Service (HydraDeskSvc)
    $pythonExe = Resolve-PythonExecutable
    $svcScript = Join-PathSegments -Base $TargetDir -Segments @('service', 'hydra_service.py')
    if ($null -eq $pythonExe) {
        Write-Warn 'Python not found in PATH; skipping HydraDeskSvc registration.'
    }
    elseif (Test-Path -LiteralPath $svcScript) {
        if ($DryRun) {
            Write-Info "[DryRun] Register Windows Service: $pythonExe `"$svcScript`" --startup auto install"
        }
        else {
            Write-Info "Registering Windows Service $script:ServiceName ..."
            & $pythonExe $svcScript --startup auto install
            if ($LASTEXITCODE -eq 0) {
                & sc.exe failure $script:ServiceName reset= 86400 actions= restart/5000/restart/15000/""/0 | Out-Null
                Write-Ok "Registered Windows Service $script:ServiceName"
            }
            else {
                Write-Warn "Service registration returned exit code $LASTEXITCODE"
            }
        }
    }
    else {
        Write-Warn "Service script not found at $svcScript"
    }

    # Optional Kernel Driver Installation Hook
    if (-not $SkipDrivers) {
        $drvInstall = Join-PathSegments -Base $TargetDir -Segments @('drivers', 'scripts', 'install-drivers.ps1')
        if (Test-Path -LiteralPath $drvInstall) {
            $builtSys = Join-PathSegments -Base $TargetDir -Segments @('drivers', 'x64', 'Release', 'hydra_input_filter.sys')
            if (Test-Path -LiteralPath $builtSys) {
                if ($DryRun) {
                    Write-Info "[DryRun] Would execute $drvInstall"
                }
                else {
                    Write-Info 'Installing built kernel drivers...'
                    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $drvInstall
                    if ($LASTEXITCODE -ne 0) {
                        Write-Warn "install-drivers.ps1 exited with code $LASTEXITCODE; User-Mode Runtime remains active."
                    }
                }
            }
            else {
                Write-Warn 'Built kernel driver binaries (.sys/.dll) not found yet (WDK 10 build required). Continuing in User-Mode Runtime.'
            }
        }
    }
    else {
        Write-Info 'Skipping kernel driver installation (-SkipDrivers).'
    }

    if ($TuneWindows) {
        Invoke-OptionalWindowsTuning
    }

    $controlExe = Join-PathSegments -Base $TargetDir -Segments @('ui', 'native', 'bin', 'HydraDesk.exe')
    $trayExe = Join-PathSegments -Base $TargetDir -Segments @('ui', 'native', 'bin', 'HydraTray.exe')
    $startCmd = Join-Path -Path $TargetDir -ChildPath 'start-hydradesk.cmd'
    $cliDir = Join-Path -Path $TargetDir -ChildPath 'cli'
    $cliCmd = Join-Path -Path $cliDir -ChildPath 'hydractl.cmd'
    $setupPs1 = Join-PathSegments -Base $TargetDir -Segments @('installer', 'HydraSetup.ps1')

    $launchTarget = $startCmd
    if (Test-Path -LiteralPath $controlExe) {
        $launchTarget = $controlExe
    }

    $createdShortcuts = @()
    if (-not $SkipShortcuts) {
        $commonPrograms = [Environment]::GetFolderPath('CommonPrograms')
        $commonDesktop = [Environment]::GetFolderPath('CommonDesktopDirectory')
        $startMenuDir = Join-Path -Path $commonPrograms -ChildPath 'HydraDesk'

        $smControl = Join-Path -Path $startMenuDir -ChildPath 'HydraDesk Control.lnk'
        New-ShortcutFile -ShortcutPath $smControl -TargetPath $launchTarget -WorkingDirectory $TargetDir -Description 'Пульт HydraDesk / HydraDesk Control'
        $createdShortcuts += $smControl

        if (Test-Path -LiteralPath $trayExe) {
            $smTray = Join-Path -Path $startMenuDir -ChildPath 'HydraDesk Tray.lnk'
            New-ShortcutFile -ShortcutPath $smTray -TargetPath $trayExe -WorkingDirectory $TargetDir -Description 'HydraDesk Control System Tray'
            $createdShortcuts += $smTray
        }

        $smUninst = Join-Path -Path $startMenuDir -ChildPath 'Uninstall HydraDesk Control.lnk'
        New-ShortcutFile `
            -ShortcutPath $smUninst `
            -TargetPath 'powershell.exe' `
            -Arguments "-NoProfile -ExecutionPolicy Bypass -File `"$setupPs1`" -Mode Uninstall" `
            -WorkingDirectory $TargetDir `
            -Description 'Uninstall HydraDesk Control'
        $createdShortcuts += $smUninst

        $deskLnk = Join-Path -Path $commonDesktop -ChildPath 'HydraDesk Control.lnk'
        New-ShortcutFile -ShortcutPath $deskLnk -TargetPath $launchTarget -WorkingDirectory $TargetDir -Description 'Пульт HydraDesk / HydraDesk Control'
        $createdShortcuts += $deskLnk
    }

    if (-not $SkipAutostart) {
        $commonStartup = [Environment]::GetFolderPath('CommonStartup')
        if (Test-Path -LiteralPath $trayExe) {
            $startupLnk = Join-Path -Path $commonStartup -ChildPath 'HydraTray.lnk'
            New-ShortcutFile -ShortcutPath $startupLnk -TargetPath $trayExe -WorkingDirectory $TargetDir -Description 'HydraDesk Control System Tray'
            $createdShortcuts += $startupLnk
        }
        if (-not $DryRun) {
            $runKey = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
            if (Test-Path -LiteralPath $runKey) {
                Set-ItemProperty -Path $runKey -Name 'HydraDeskAutostart' -Value "`"$cliCmd`" -autostart" -ErrorAction SilentlyContinue
            }
        }
    }

    if (-not $SkipPath) {
        Add-ToEnvironmentPath -Entry $cliDir -Scope 'Machine'
    }

    $manifest = [ordered]@{
        app_name     = $script:AppName
        version      = $script:AppVersion
        mode         = 'System'
        install_dir  = $TargetDir
        cli_path     = $cliDir
        service_name = $script:ServiceName
        shortcuts    = $createdShortcuts
        installed_at = (Get-Date).ToUniversalTime().ToString('o')
    }
    if (-not $DryRun) {
        $manifestPath = Join-Path -Path $TargetDir -ChildPath 'install-manifest.json'
        $manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
    }

    Write-Ok "System-Mode installation complete in $TargetDir"
}

function Uninstall-HydraDesk {
    param([string]$TargetDir)

    Write-Info 'Starting HydraDesk Control uninstallation...'
    Stop-RunningHydraProcesses

    $candidateDirs = @()
    if (-not [string]::IsNullOrWhiteSpace($TargetDir)) {
        $candidateDirs += $TargetDir
    }
    $userDefault = Join-PathSegments -Base $env:LOCALAPPDATA -Segments @('Programs', 'HydraDesk')
    $sysDefault = Join-Path -Path $env:ProgramFiles -ChildPath 'HydraDesk'
    foreach ($d in @($userDefault, $sysDefault)) {
        if ($candidateDirs -notcontains $d) {
            $candidateDirs += $d
        }
    }

    # Uninstall Windows Service if present and elevated
    $svc = Get-Service -Name $script:ServiceName -ErrorAction SilentlyContinue
    if ($null -ne $svc) {
        if (Test-IsAdministrator) {
            if ($DryRun) {
                Write-Info "[DryRun] Remove Windows Service $script:ServiceName"
            }
            else {
                $pythonExe = Resolve-PythonExecutable
                $removed = $false
                foreach ($cdir in $candidateDirs) {
                    $svcScript = Join-PathSegments -Base $cdir -Segments @('service', 'hydra_service.py')
                    if (($null -ne $pythonExe) -and (Test-Path -LiteralPath $svcScript)) {
                        & $pythonExe $svcScript remove | Out-Null
                        if ($LASTEXITCODE -eq 0) {
                            $removed = $true
                            break
                        }
                    }
                }
                if (-not $removed) {
                    & sc.exe delete $script:ServiceName | Out-Null
                }
                Write-Ok "Removed Windows Service $script:ServiceName"
            }
        }
        else {
            Write-Warn "Cannot remove service $script:ServiceName without Administrator privileges."
        }
    }

    # Remove shortcuts, PATH, Run hooks, and installed directories
    foreach ($cdir in $candidateDirs) {
        $cliDir = Join-Path -Path $cdir -ChildPath 'cli'
        Remove-FromEnvironmentPath -Entry $cliDir -Scope 'User'
        if (Test-IsAdministrator) {
            Remove-FromEnvironmentPath -Entry $cliDir -Scope 'Machine'
        }

        $manifestPath = Join-Path -Path $cdir -ChildPath 'install-manifest.json'
        if (Test-Path -LiteralPath $manifestPath) {
            try {
                $m = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($null -ne $m -and $null -ne $m.PSObject.Properties['shortcuts']) {
                    foreach ($sc in $m.shortcuts) {
                        if ((Test-Path -LiteralPath $sc) -and (-not $DryRun)) {
                            Remove-Item -LiteralPath $sc -Force -ErrorAction SilentlyContinue
                        }
                    }
                }
            }
            catch {
                # Continue cleanup below
            }
        }

        if (Test-Path -LiteralPath $cdir) {
            if ($DryRun) {
                Write-Info "[DryRun] Remove directory $cdir"
            }
            else {
                Remove-Item -LiteralPath $cdir -Recurse -Force -ErrorAction SilentlyContinue
                Write-Ok "Removed installation directory $cdir"
            }
        }
    }

    # Remove standard shortcuts
    $shortcutCleanup = @(
        (Join-PathSegments -Base ([Environment]::GetFolderPath('Programs')) -Segments @('HydraDesk')),
        (Join-Path -Path ([Environment]::GetFolderPath('Desktop')) -ChildPath 'HydraDesk Control.lnk'),
        (Join-Path -Path ([Environment]::GetFolderPath('Startup')) -ChildPath 'HydraTray.lnk')
    )
    if (Test-IsAdministrator) {
        $shortcutCleanup += (Join-Path -Path ([Environment]::GetFolderPath('CommonPrograms')) -ChildPath 'HydraDesk')
        $shortcutCleanup += (Join-Path -Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) -ChildPath 'HydraDesk Control.lnk')
        $shortcutCleanup += (Join-Path -Path ([Environment]::GetFolderPath('CommonStartup')) -ChildPath 'HydraTray.lnk')
    }
    foreach ($pathItem in $shortcutCleanup) {
        if (Test-Path -LiteralPath $pathItem) {
            if ($DryRun) {
                Write-Info "[DryRun] Remove $pathItem"
            }
            else {
                Remove-Item -LiteralPath $pathItem -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    }

    # Remove Run registry hooks
    if (-not $DryRun) {
        Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'HydraDeskAutostart' -ErrorAction SilentlyContinue
        if (Test-IsAdministrator) {
            Remove-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run' -Name 'HydraDeskAutostart' -ErrorAction SilentlyContinue
        }
    }

    # Remove config/data unless -KeepConfig
    if ($KeepConfig) {
        Write-Info 'Preserving user configuration, profiles, and DPAPI vault (-KeepConfig).'
    }
    else {
        $dataDirs = @((Join-Path -Path $env:LOCALAPPDATA -ChildPath 'HydraDesk'))
        if (Test-IsAdministrator) {
            $dataDirs += (Join-Path -Path $env:ProgramData -ChildPath 'HydraDesk')
        }
        foreach ($ddir in $dataDirs) {
            if (Test-Path -LiteralPath $ddir) {
                if ($DryRun) {
                    Write-Info "[DryRun] Remove data directory $ddir"
                }
                else {
                    Remove-Item -LiteralPath $ddir -Recurse -Force -ErrorAction SilentlyContinue
                    Write-Ok "Removed data directory $ddir"
                }
            }
        }
    }

    Write-Ok 'HydraDesk Control uninstallation finished.'
}

# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    if ($Mode -eq 'System') {
        $InstallDir = Join-Path -Path $env:ProgramFiles -ChildPath 'HydraDesk'
    }
    elseif ($Mode -eq 'User') {
        $InstallDir = Join-PathSegments -Base $env:LOCALAPPDATA -Segments @('Programs', 'HydraDesk')
    }
}

switch ($Mode) {
    'User' {
        Install-UserMode -TargetDir $InstallDir
    }
    'System' {
        Install-SystemMode -TargetDir $InstallDir
    }
    'Uninstall' {
        Uninstall-HydraDesk -TargetDir $InstallDir
    }
}
