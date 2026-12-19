# Cere cheile API cu text ascuns și le scrie în .env (local, ignorat de git).
# Cheile nu sunt afișate și nu ajung nicăieri altundeva.
# Folosire:  powershell -ExecutionPolicy Bypass -File .\set-keys.ps1
#            powershell -ExecutionPolicy Bypass -File .\set-keys.ps1 ANAM_API_KEY   (doar anumite chei)
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Only)
$Only = @($Only | ForEach-Object { $_ -split ',' } | Where-Object { $_ })

$ErrorActionPreference = "Stop"
$envFile = Join-Path $PSScriptRoot ".env"
$example = Join-Path $PSScriptRoot ".env.example"
if (-not (Test-Path $envFile)) { Copy-Item $example $envFile }

$keys = @(
    @{ Name = "ANAM_API_KEY";       Info = "Anam (fete live)" },
    @{ Name = "ELEVENLABS_API_KEY"; Info = "ElevenLabs (calea Anam)" },
    @{ Name = "ELEVEN_API_KEY";     Info = "ElevenLabs TTS (calea LiveKit)" },
    @{ Name = "LIVEKIT_URL";        Info = "LiveKit URL (wss://...)" },
    @{ Name = "LIVEKIT_API_KEY";    Info = "LiveKit API key" },
    @{ Name = "LIVEKIT_API_SECRET"; Info = "LiveKit API secret" },
    @{ Name = "DEEPGRAM_API_KEY";   Info = "Deepgram" },
    @{ Name = "LLM_API_KEY";        Info = "LLM compatibil OpenAI" },
    @{ Name = "SIMLI_API_KEY";      Info = "Simli (optional)" }
)
if ($Only) { $keys = $keys | Where-Object { $Only -contains $_.Name } }

$lines = [System.Collections.Generic.List[string]]::new()
$lines.AddRange([string[]](Get-Content -LiteralPath $envFile -Encoding UTF8))

function Test-HasValue([string]$name) {
    foreach ($l in $lines) { if ($l -match "^$([regex]::Escape($name))=(.+)$") { return $true } }
    return $false
}

function Set-EnvLine([string]$name, [string]$value) {
    $pattern = "^$([regex]::Escape($name))="
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match $pattern) { $lines[$i] = "$name=$value"; return }
    }
    $lines.Add("$name=$value")
}

Write-Host "Enter = sari peste (pastreaza valoarea existenta). Textul tastat/lipit nu se vede." -ForegroundColor Cyan
$changed = 0
foreach ($k in $keys) {
    $status = if (Test-HasValue $k.Name) { "setata" } else { "goala" }
    $secure = Read-Host -AsSecureString "$($k.Name)  [$($k.Info)] ($status)"
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    $plain = $plain.Trim()
    if ($plain) { Set-EnvLine $k.Name $plain; $changed++ }
    $plain = $null
}

$mock = Read-Host "Pornesti in mod live (COMISIA_MOCK=0)? [d/N]"
if ($mock -match '^[dDyY]') { Set-EnvLine "COMISIA_MOCK" "0"; $changed++ }
elseif ($mock -match '^[nN]') { Set-EnvLine "COMISIA_MOCK" "1"; $changed++ }

# UTF-8 fara BOM, ca prima linie sa fie citita corect.
[System.IO.File]::WriteAllLines($envFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Gata: $changed valori actualizate in .env (fara sa fie afisate)." -ForegroundColor Green
