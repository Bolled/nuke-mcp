# setup_workstation.ps1  -  run on EVERY machine (PC and laptop) in a normal (NOT admin) PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\setup_workstation.ps1 -Server DESKTOP-HTG8TPR
#
# -Server : computer name of the PC that stores the pipeline (Tailscale MagicDNS name works too)
# -Share  : share name (default "Pipeline")
# -Drive  : drive letter used everywhere (default "P")

param(
    [Parameter(Mandatory = $true)][string]$Server,
    [string]$Share = "Pipeline",
    [string]$Drive = "P"
)
$ErrorActionPreference = "Stop"

# 1. Same drive letter on every machine
$isServer = ($env:COMPUTERNAME -ieq $Server)
if ($isServer) { $unc = "\\localhost\$Share" } else { $unc = "\\$Server\$Share" }

$existing = Get-PSDrive -Name $Drive -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Drive ${Drive}: already exists -> $($existing.DisplayRoot)"
    if ($existing.DisplayRoot -and ($existing.DisplayRoot -ine $unc)) {
        Write-Warning "Drive ${Drive}: points to $($existing.DisplayRoot), expected $unc. Run: net use ${Drive}: /delete  and start again."
    }
} else {
    net use "${Drive}:" $unc /persistent:yes
    if ($LASTEXITCODE -ne 0) { throw "Could not map $unc to ${Drive}:" }
    Write-Host "Mapped ${Drive}: -> $unc"
}
$root = "${Drive}:\"

# 2. Skeleton (safe to re-run)
$dirs = @(
    "_pipeline\nuke", "_pipeline\nuke\gizmos", "_pipeline\nuke\python",
    "_pipeline\houdini\otls", "_pipeline\houdini\scripts",
    "_pipeline\blender\scripts\addons", "_pipeline\blender\scripts\startup",
    "_pipeline\adobe\ae_scripts", "_pipeline\adobe\premiere_presets",
    "_pipeline\adobe\ps_actions", "_pipeline\adobe\ai_templates",
    "_pipeline\color\luts", "_pipeline\tools",
    "_library\stock_footage", "_library\elements", "_library\gfx", "_library\logos",
    "_library\hdri", "_library\textures", "_library\models", "_library\sfx",
    "_library\music", "_library\fonts",
    "projects", "_archive"
)
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
Write-Host "Folder skeleton OK on $root"

# 3. Environment variables (user level)
function Add-ToUserVar([string]$name, [string]$value) {
    $cur = [Environment]::GetEnvironmentVariable($name, "User")
    if ([string]::IsNullOrEmpty($cur)) { $new = $value }
    elseif (($cur -split ";") -contains $value) { Write-Host "$name already has $value"; return }
    else { $new = "$value;$cur" }
    [Environment]::SetEnvironmentVariable($name, $new, "User")
    Write-Host "$name = $new"
}
[Environment]::SetEnvironmentVariable("PIPE_ROOT", $root, "User")
Write-Host "PIPE_ROOT = $root"
Add-ToUserVar "NUKE_PATH" "${Drive}:/_pipeline/nuke"
$hp = [Environment]::GetEnvironmentVariable("HOUDINI_PATH", "User")
if ([string]::IsNullOrEmpty($hp)) {
    [Environment]::SetEnvironmentVariable("HOUDINI_PATH", "${Drive}:/_pipeline/houdini;&", "User")
    Write-Host "HOUDINI_PATH = ${Drive}:/_pipeline/houdini;&"
}

Write-Host ""
Write-Host "Done. Restart Nuke / Houdini / Claude so they see the new variables."
Write-Host "Blender: Edit > Preferences > File Paths > Script Directories > add ${Drive}:\_pipeline\blender\scripts"
