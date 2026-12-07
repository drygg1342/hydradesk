<#
.SYNOPSIS
    Generates and trusts a local SHA-256 test code-signing certificate for HydraDesk Control drivers.
.DESCRIPTION
    Creates a self-signed SHA-256 Code Signing certificate ("CN=HydraDesk Control Test Driver Cert")
    in Cert:\LocalMachine\My, exports the public .cer file, and imports it into
    Cert:\LocalMachine\Root and Cert:\LocalMachine\TrustedPublisher.
    Requires Administrator privileges.
#>
[CmdletBinding()]
param(
    [string]$Subject = 'CN=HydraDesk Control Test Driver Cert',
    [string]$OutputCerPath = '',
    [int]$ValidYears = 5,
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'This script must be run from an elevated Administrator PowerShell session.'
    }
}

Assert-Administrator

if (-not $OutputCerPath) {
    $certDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'certs'
    if (-not (Test-Path -LiteralPath $certDir)) {
        New-Item -ItemType Directory -Path $certDir -Force | Out-Null
    }
    $OutputCerPath = Join-Path $certDir 'HydraTestDriver.cer'
}

$existing = Get-ChildItem -Path 'Cert:\LocalMachine\My' |
    Where-Object { $_.Subject -eq $Subject } |
    Sort-Object NotAfter -Descending |
    Select-Object -First 1

if ($existing -and (-not $Force)) {
    Write-Host ("Reusing existing certificate: {0} (Thumbprint: {1})" -f $existing.Subject, $existing.Thumbprint) -ForegroundColor Green
    $cert = $existing
} else {
    if ($existing -and $Force) {
        Write-Host ("Removing existing certificate {0} due to -Force..." -f $existing.Thumbprint) -ForegroundColor Yellow
        Remove-Item -LiteralPath $existing.PSPath -Force
    }

    Write-Host ("Creating SHA-256 Code Signing certificate: {0}" -f $Subject) -ForegroundColor Cyan
    $cert = New-SelfSignedCertificate `
        -Type CodeSigningCert `
        -Subject $Subject `
        -FriendlyName 'HydraDesk Control Test Driver Signing Certificate' `
        -HashAlgorithm 'SHA256' `
        -KeyAlgorithm 'RSA' `
        -KeyLength 2048 `
        -KeySpec Signature `
        -KeyUsage DigitalSignature `
        -CertStoreLocation 'Cert:\LocalMachine\My' `
        -NotAfter (Get-Date).AddYears($ValidYears)
}

$outDir = Split-Path -Parent $OutputCerPath
if ($outDir -and (-not (Test-Path -LiteralPath $outDir))) {
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
}

Export-Certificate -Cert $cert -FilePath $OutputCerPath -Type CERT -Force | Out-Null
Write-Host ("Exported public certificate to: {0}" -f $OutputCerPath) -ForegroundColor Green

Import-Certificate -FilePath $OutputCerPath -CertStoreLocation 'Cert:\LocalMachine\Root' | Out-Null
Import-Certificate -FilePath $OutputCerPath -CertStoreLocation 'Cert:\LocalMachine\TrustedPublisher' | Out-Null

Write-Host 'Imported certificate into LocalMachine\Root and LocalMachine\TrustedPublisher.' -ForegroundColor Green
Write-Host ("Thumbprint: {0}" -f $cert.Thumbprint)
Write-Host 'Next step (if test-signing kernel drivers on a test machine):' -ForegroundColor Yellow
Write-Host '  bcdedit /set testsigning on  (then reboot; requires UEFI Secure Boot disabled)' -ForegroundColor Yellow
exit 0
