# setup_server.ps1  -  run ONCE on the PC that stores the pipeline, as ADMINISTRATOR:
#   powershell -ExecutionPolicy Bypass -File .\setup_server.ps1
#   powershell -ExecutionPolicy Bypass -File .\setup_server.ps1 -Root "E:\Pipeline"
#
# Creates the pipeline folder, shares it as "Pipeline" for your Windows account,
# opens file sharing for the home network and for Tailscale (100.64.0.0/10).

param(
    [string]$Root = "E:\Pipeline",
    [string]$Share = "Pipeline"
)
$ErrorActionPreference = "Stop"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Run this script in PowerShell opened as Administrator." }

# 1. Folder
New-Item -ItemType Directory -Force -Path $Root | Out-Null
Write-Host "Folder: $Root"

# 2. Share for the current user only (log in from other devices with this account)
$user = "$env:USERDOMAIN\$env:USERNAME"
if (Get-SmbShare -Name $Share -ErrorAction SilentlyContinue) {
    Write-Host "Share '$Share' already exists"
} else {
    New-SmbShare -Name $Share -Path $Root -FullAccess $user | Out-Null
    Write-Host "Shared as \\$env:COMPUTERNAME\$Share (full access: $user)"
}

# 3. Home network: private profile + file sharing rules
Get-NetConnectionProfile | Where-Object { $_.InterfaceAlias -notlike "*Tailscale*" } |
    Set-NetConnectionProfile -NetworkCategory Private
Enable-NetFirewallRule -Group "@FirewallAPI.dll,-28502"      # File and Printer Sharing

# 4. Tailscale: allow SMB from your tailnet only
if (-not (Get-NetFirewallRule -DisplayName "SMB over Tailscale" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "SMB over Tailscale" -Direction Inbound -Protocol TCP `
        -LocalPort 445 -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any | Out-Null
}
Write-Host "Firewall: file sharing on home network + Tailscale"

Write-Host ""
Write-Host "Done. Next, in a NORMAL (not admin) PowerShell on this PC:"
Write-Host "  powershell -ExecutionPolicy Bypass -File .\setup_workstation.ps1 -Server $env:COMPUTERNAME"
