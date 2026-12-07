<#
.SYNOPSIS
    PowerShell 5.1 shim for HydraDesk Control CLI (hydractl).
.DESCRIPTION
    Invokes `python -m cli.hydractl` with all arguments forwarded verbatim and
    preserves exact exit codes (critical for HydraDesk `-wpn` returning 0..12).
#>

$asterRoot = Split-Path -Parent $PSScriptRoot
$prevPythonPath = $env:PYTHONPATH

try {
    if ([string]::IsNullOrEmpty($prevPythonPath)) {
        $env:PYTHONPATH = $asterRoot
    }
    else {
        $env:PYTHONPATH = "$asterRoot;$prevPythonPath"
    }

    $pythonExe = $null
    $pythonPrefixArgs = @()

    if (-not [string]::IsNullOrWhiteSpace($env:HYDRA_PYTHON)) {
        $pythonExe = $env:HYDRA_PYTHON
    }
    else {
        $pyCmd = Get-Command -Name 'python' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $pyCmd) {
            $pythonExe = $pyCmd.Source
        }
        else {
            $launcherCmd = Get-Command -Name 'py' -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $launcherCmd) {
                $pythonExe = $launcherCmd.Source
                $pythonPrefixArgs = @('-3')
            }
        }
    }

    if ([string]::IsNullOrWhiteSpace($pythonExe)) {
        [Console]::Error.WriteLine('Error: Python 3.12+ not found in PATH. Set HYDRA_PYTHON or install Python 3.')
        exit 9009
    }

    $invokeArgs = @()
    $invokeArgs += $pythonPrefixArgs
    $invokeArgs += @('-m', 'cli.hydractl')
    foreach ($a in $args) {
        $invokeArgs += $a
    }

    & $pythonExe @invokeArgs
    $exitCode = $LASTEXITCODE
    if ($null -eq $exitCode) {
        $exitCode = 0
    }
    exit $exitCode
}
finally {
    if ($null -eq $prevPythonPath) {
        Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    }
    else {
        $env:PYTHONPATH = $prevPythonPath
    }
}
