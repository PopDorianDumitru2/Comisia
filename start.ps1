# Incarca .env in mediul procesului si porneste serverul local.
# Folosire:  powershell -ExecutionPolicy Bypass -File .\start.ps1          (frontend + token server)
#            powershell -ExecutionPolicy Bypass -File .\start.ps1 demo     (demo: fete false, zero minute consumate)
#            powershell -ExecutionPolicy Bypass -File .\start.ps1 agent    (agentul LiveKit: "agent dev")
param([ValidateSet("server", "demo", "agent")][string]$What = "server")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$envFile = Join-Path $PSScriptRoot ".env"
if (Test-Path $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        if ($line -match '^\s*#' -or $line -notmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { continue }
        $name = $Matches[1]; $value = $Matches[2].Trim()
        if ($value.Length -ge 2 -and $value[0] -eq $value[-1] -and '"', "'" -contains [string]$value[0]) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        # Valorile goale nu suprascriu default-urile din cod.
        if ($value -ne "") { Set-Item -Path "Env:$name" -Value $value }
    }
}
if ($What -eq "demo") { $env:COMISIA_MOCK = "1"; Write-Host "Mod demo: nicio sesiune live, niciun minut consumat." -ForegroundColor Cyan }
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = "src"

$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "py" }
$pyArgs = if ($python -eq "py") { @("-3.12") } else { @() }

if ($What -eq "agent") {
    & $python @pyArgs -m comisia_live.agent dev
} else {
    & $python @pyArgs -m comisia_live.token_server
}
