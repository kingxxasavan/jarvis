<#
Jarvis agent install (or repair) for the main PC or the Lenovo. From the repo folder:

  powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1                 main PC
  powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1 -Role lenovo    the Lenovo

Run it again any time to repair. -Reconfigure asks for the server and the device key again.
On the Lenovo, copy agent\models from the PC first, or pass -ModelsFrom <that folder>.
#>
param(
    [ValidateSet("pc", "lenovo")] [string] $Role = "pc",
    [string] $HailMaryModels = "C:\Users\patel\Hail mary\backend\models",
    [string] $WhisperModel = "C:\Users\patel\Jarvis\models\whisper-large-v3-turbo",
    [string] $ModelsFrom = "",
    [switch] $Reconfigure,
    [switch] $NoTask
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo

function Say([string] $Text) {
    Write-Host ""
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Fail([string] $Text) {
    Write-Host ""
    Write-Host "ERROR: $Text" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path (Join-Path $Repo "agent\pyproject.toml"))) {
    Fail "Run this from the jarvis repo: powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1"
}

# ---- 1. uv and Python -------------------------------------------------------
Say "Checking uv"
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) {
    Write-Host "Installing uv (the Python manager)..."
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = (Join-Path $env:USERPROFILE ".local\bin") + ";" + $env:Path
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) { Fail "uv didn't install. Get it from https://docs.astral.sh/uv/ and run this again." }
}
$UvExe = $uv.Source

$Gpu = $false
try {
    $Gpu = @(Get-CimInstance Win32_VideoController | Where-Object { $_.Name -match "NVIDIA" }).Count -gt 0
} catch { }
if ($Gpu) { Write-Host "NVIDIA graphics found: speech-to-text will run on the GPU." }
else { Write-Host "No NVIDIA graphics: speech-to-text will run on the CPU (small.en)." }

# A running agent keeps files in .venv open and Windows won't let uv replace them.
if (Get-ScheduledTask -TaskName "Jarvis Agent" -ErrorAction SilentlyContinue) {
    Write-Host "Stopping the running Jarvis agent while its files are updated..."
    Stop-ScheduledTask -TaskName "Jarvis Agent" -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

Say "Installing Python 3.12 and the agent (the first time downloads a couple of GB)"
& $UvExe sync --package jarvis-agent --no-dev --frozen
if ($LASTEXITCODE -ne 0) { Fail "uv sync failed (the error is above)." }
$Py = Join-Path $Repo ".venv\Scripts\python.exe"
$PyW = Join-Path $Repo ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $Py)) { Fail "the Python environment wasn't created in .venv" }

# ---- 2. Voice and listening models -----------------------------------------
Say "Copying the voice models into agent\models"
$Models = Join-Path $Repo "agent\models"
New-Item -ItemType Directory -Force -Path $Models | Out-Null
$Sources = @()
if ($ModelsFrom) { $Sources += $ModelsFrom }
$Sources += $HailMaryModels
$Files = @("jarvis-high.onnx", "jarvis-high.onnx.json", "silero_vad.onnx", "smart-turn-v3.2-cpu.onnx", "jarvis.onnx")
foreach ($name in $Files) {
    $dest = Join-Path $Models $name
    if (Test-Path $dest) { continue }
    foreach ($src in $Sources) {
        $from = Join-Path $src $name
        if (Test-Path $from) {
            Copy-Item -LiteralPath $from -Destination $dest
            Write-Host "  copied $name"
            break
        }
    }
}
if (-not (Test-Path (Join-Path $Models "jarvis-high.onnx"))) {
    Fail ("The Jarvis voice (jarvis-high.onnx) wasn't found in: " + ($Sources -join ", ") +
          ". Copy agent\models from the PC to this machine, or pass -ModelsFrom <folder>, then run this again.")
}

if ($Gpu) {
    $wDest = Join-Path $Models "whisper-large-v3-turbo"
    if (-not (Test-Path (Join-Path $wDest "model.bin"))) {
        $wSrc = $WhisperModel
        if ($ModelsFrom -and (Test-Path (Join-Path $ModelsFrom "whisper-large-v3-turbo\model.bin"))) {
            $wSrc = Join-Path $ModelsFrom "whisper-large-v3-turbo"
        }
        if (Test-Path (Join-Path $wSrc "model.bin")) {
            Write-Host "  copying whisper-large-v3-turbo (big, give it a minute)..."
            Copy-Item -LiteralPath $wSrc -Destination $wDest -Recurse -Force
        } else {
            Write-Host "  No faster-whisper copy of large-v3-turbo found; it downloads during the voice check."
        }
    }
}

# ---- 3. Server and device key ----------------------------------------------
$CfgPath = Join-Path $Repo "agent.toml"
$KeyPath = Join-Path $Repo "agent.secrets.toml"

if ($Reconfigure -or -not (Test-Path $CfgPath)) {
    Say "Connecting to your server"
    $server = (Read-Host "Your Jarvis domain (like jarvis.example.com)").Trim()
    $server = $server -replace '^(https?|wss?)://', '' -replace '/.*$', ''
    if ($server -notmatch '^[A-Za-z0-9.-]+$') { Fail "that doesn't look like a domain: $server" }
    $phones = Read-Host "Do you use headphones on this machine? (y/n)"
    if ($phones -match '^[yY]') { $barge = "speech" } else { $barge = "wake" }
    if ($Gpu) { $stt = "auto" } else { $stt = "cpu" }
    $toml = @"
[link]
url = "wss://$server/ws/device"
device_id = "$Role"
role = "$Role"

[listen]
barge_in_ms = 250
follow_up_s = 8
wake_threshold = 0.5
barge_in = "$barge"

[voice]
enabled = true
models_dir = "agent/models"
stt_device = "$stt"
"@
    Set-Content -LiteralPath $CfgPath -Value $toml -Encoding ASCII
    if ($barge -eq "wake") {
        Write-Host "Speakers mode: say 'Hey Jarvis' to stop him mid-sentence (talking over him won't)."
    }
}

if ($Reconfigure -or -not (Test-Path $KeyPath)) {
    Write-Host ""
    Write-Host "Use the $Role key the server installer printed. Lost it? On the server run:"
    Write-Host "  sudo bash /opt/jarvis/server/pair.sh $Role $Role"
    $secure = Read-Host "Paste the device key" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if ($key.Length -lt 16 -or $key -notmatch '^[A-Za-z0-9_-]+$') {
        Fail "that doesn't look like a device key. Run pair.sh again and paste the whole line."
    }
    Set-Content -LiteralPath $KeyPath -Value ('key = "' + $key + '"') -Encoding ASCII
    $key = $null
    $me = $env:USERDOMAIN + "\" + $env:USERNAME
    icacls $KeyPath /inheritance:r /grant:r ($me + ":F") | Out-Null
}

# ---- 4. Wake word and a voice check ------------------------------------------
Say "Downloading the wake word models"
& $Py -m jarvis_agent --fetch-models
if ($LASTEXITCODE -ne 0) { Fail "couldn't download the wake word models (the error is above)." }

Say "Voice check: you should hear 'All systems ready, sir.'"
& $Py -m jarvis_agent --check
if ($LASTEXITCODE -ne 0) { Fail "the voice check failed (the error is above)." }

# ---- 5. Start at logon -------------------------------------------------------
if (-not $NoTask) {
    Say "Starting Jarvis now and at every logon"
    $TaskName = "Jarvis Agent"
    $Logs = Join-Path $Repo "logs"
    New-Item -ItemType Directory -Force -Path $Logs | Out-Null
    $LogFile = Join-Path $Logs "agent.log"
    $me = $env:USERDOMAIN + "\" + $env:USERNAME
    $action = New-ScheduledTaskAction -Execute $PyW `
        -Argument ("-m jarvis_agent --role $Role --log-file `"" + $LogFile + "`"") `
        -WorkingDirectory $Repo
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $me
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
        -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $TaskName
}

Say "Done"
Write-Host "Jarvis runs in the background. Log: $Repo\logs\agent.log"
Write-Host "Say: 'Hey Jarvis, what do you know about Deval?'"
Write-Host "If he can't hear you: Settings > Privacy > Microphone > let desktop apps use the microphone."
Write-Host "Stop him:  Stop-ScheduledTask 'Jarvis Agent'      Start:  Start-ScheduledTask 'Jarvis Agent'"
