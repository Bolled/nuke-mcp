# deploy.ps1  -  copy pipeline tools from this repo to the shared drive.
# Run in a normal PowerShell after setup_workstation.ps1 (P: must exist):
#   powershell -ExecutionPolicy Bypass -File .\deploy.ps1
# Re-run after every change in the repo. Safe to run from any machine.

param([string]$Drive = "P")
$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)    # ...\nuke-mcp
$pipe = "${Drive}:\_pipeline"
if (-not (Test-Path $pipe)) { throw "$pipe not found. Run setup_workstation.ps1 first." }

$nukeDst = Join-Path $pipe "nuke"
$aeDst = Join-Path $pipe "adobe\ae_scripts"
New-Item -ItemType Directory -Force -Path $nukeDst, $aeDst | Out-Null

$copies = @(
    @("nuke_addon\nuke_mcp_addon.py", $nukeDst),
    @("nuke_addon\mcp_templates.py", $nukeDst),
    @("pipeline\nuke\premiere_shots.py", $nukeDst),
    @("pipeline\nuke\menu.py", $nukeDst),
    @("pipeline\nuke\init.py", $nukeDst),
    @("pipeline\adobe\Pipeline_ImportShots.jsx", $aeDst)
)
foreach ($c in $copies) {
    Copy-Item (Join-Path $repo $c[0]) $c[1] -Force
    Write-Host ("copied  {0}  ->  {1}" -f $c[0], $c[1])
}

# Old local copies in .nuke would shadow the shared ones: move them aside once.
$local = Join-Path $env:USERPROFILE ".nuke"
foreach ($f in @("nuke_mcp_addon.py", "mcp_templates.py", "premiere_shots.py")) {
    $p = Join-Path $local $f
    if (Test-Path $p) {
        Move-Item $p "$p.local_backup" -Force
        Write-Host "moved local copy aside: $p"
    }
}
$cache = Join-Path $local "__pycache__"
if (Test-Path $cache) {
    Get-ChildItem $cache -Filter "*mcp*" | Remove-Item -Force -ErrorAction SilentlyContinue
    Get-ChildItem $cache -Filter "premiere_shots*" | Remove-Item -Force -ErrorAction SilentlyContinue
}

# Menu lines now come from P:\_pipeline\nuke\menu.py - remove ours from the local menu.py
$menu = Join-Path $local "menu.py"
if (Test-Path $menu) {
    $keep = Get-Content $menu | Where-Object {
        $_ -notmatch "nuke_mcp_addon|mcp_templates|premiere_shots"
    }
    Set-Content -Path $menu -Value $keep -Encoding ASCII
    Write-Host "cleaned $menu"
}

Write-Host ""
Write-Host "Deployed. Restart Nuke: menus MCP, Templates, Pipeline come from $nukeDst"
Write-Host "After Effects: File > Scripts > Run Script File > $aeDst\Pipeline_ImportShots.jsx"
