<#
Jarvis agent install (or repair) for the main PC or the Lenovo. From the repo folder:

  powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1                 main PC
  powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1 -Role lenovo    the Lenovo

It links to the server over SSH: it asks the server's address and your root password once,
then the agent keeps its own SSH tunnel open (a key made here that can only reach Jarvis).
Run it again any time to repair. -Reconfigure links to the server again (new keys).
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

$SshExe = Get-Command ssh.exe -ErrorAction SilentlyContinue
$KeygenExe = Get-Command ssh-keygen.exe -ErrorAction SilentlyContinue
if (-not $SshExe -or -not $KeygenExe) {
    Fail "Windows' SSH client is missing. Settings > System > Optional features > add 'OpenSSH Client', then run this again."
}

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
# Stopping the task ends pythonw but not its ssh tunnel, which would keep the tunnel's port.
Get-CimInstance Win32_Process -Filter "Name = 'ssh.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*127.0.0.1:18765:*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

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

# ---- 3. Link to the server over SSH ------------------------------------------
$CfgPath = Join-Path $Repo "agent.toml"
$KeyPath = Join-Path $Repo "agent.secrets.toml"
$SshKey = Join-Path $Repo "agent.ssh_key"
$Linked = (Test-Path $CfgPath) -and (Test-Path $KeyPath) -and (Test-Path $SshKey) -and
    (Select-String -LiteralPath $CfgPath -Pattern '^\[tunnel\]' -Quiet)

if ($Reconfigure -or -not $Linked) {
    Say "Linking to your server over SSH"
    $addr = (Read-Host "Your server's address (the IP you SSH to, like 162.35.187.227)").Trim()
    $addr = $addr -replace '^(ssh|https?|wss?)://', '' -replace '/.*$', '' -replace '^.*@', ''
    $port = 22
    if ($addr -match '^(.+):(\d+)$') { $addr = $Matches[1]; $port = [int]$Matches[2] }
    if ($addr -notmatch '^[A-Za-z0-9.-]+$') { Fail "that doesn't look like an address: $addr" }
    $login = (Read-Host "Login for the setup (Enter = root)").Trim()
    if (-not $login) { $login = "root" }

    if ($Reconfigure -or -not (Test-Path $SshKey)) {
        Remove-Item -LiteralPath $SshKey, "$SshKey.pub" -Force -ErrorAction SilentlyContinue
        $kg = Start-Process -FilePath $KeygenExe.Source -NoNewWindow -Wait -PassThru `
            -ArgumentList ('-q -t ed25519 -N "" -f "' + $SshKey + '" -C jarvis-' + $Role)
        if ($kg.ExitCode -ne 0 -or -not (Test-Path "$SshKey.pub")) { Fail "ssh-keygen couldn't make the tunnel key." }
    }
    $me = $env:USERDOMAIN + "\" + $env:USERNAME
    icacls $SshKey /inheritance:r /grant:r ($me + ":F") | Out-Null  # Windows ssh refuses a key others can read
    $pub = (Get-Content -LiteralPath "$SshKey.pub" -Raw).Trim()

    # The memory pack goes along if it's here: memory\memory-pack, or the zip in Downloads.
    $lines = @($pub)
    $packDir = Join-Path $Repo "memory\memory-pack"
    $zip = Join-Path $env:USERPROFILE "Downloads\jarvis-memory-pack.zip"
    $tmp = Join-Path $env:TEMP ("jarvis-pack-" + [guid]::NewGuid().ToString("N"))
    try {  # never stops the install: without a pack the server keeps what it has
        if (-not (Test-Path (Join-Path $packDir "pack.json")) -and (Test-Path $zip)) {
            Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
            $packDir = Join-Path $tmp "memory-pack"
        }
        $TarExe = Get-Command tar.exe -ErrorAction SilentlyContinue
        if ((Test-Path (Join-Path $packDir "pack.json")) -and $TarExe) {
            New-Item -ItemType Directory -Force -Path $tmp | Out-Null
            $tgz = Join-Path $tmp "pack.tgz"
            & $TarExe.Source -czf $tgz -C (Split-Path -Parent $packDir) "memory-pack"
            if ($LASTEXITCODE -eq 0) {
                $lines += [Convert]::ToBase64String([IO.File]::ReadAllBytes($tgz))
                Write-Host "Sending your memory pack too."
            }
        } else {
            Write-Host "No memory pack here (memory\memory-pack or Downloads\jarvis-memory-pack.zip): skipped."
        }
    } catch {
        Write-Host ("Couldn't read the memory pack, skipped: " + $_.Exception.Message)
        $lines = @($pub)
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    $remote = "bash /opt/jarvis/server/add-device.sh $Role"
    if ($login -ne "root") { $remote = "sudo -n " + $remote }  # needs sudo without a password
    Write-Host "Logging in to $login@$addr once (type the server password if it asks)..."
    $out = $lines | & $SshExe.Source -o StrictHostKeyChecking=accept-new -p $port "$login@$addr" $remote
    $lines = $null
    $devkey = @($out | Where-Object { $_ -match '^[A-Za-z0-9_-]{16,}$' }) | Select-Object -Last 1
    $out = $null
    if ($LASTEXITCODE -ne 0 -or -not $devkey) {
        Fail ("the server didn't give a device key (the error is above). Check the address and password, " +
              "and that server/install.sh has run on it.")
    }
    Set-Content -LiteralPath $KeyPath -Value ('key = "' + $devkey + '"') -Encoding ASCII
    $devkey = $null
    icacls $KeyPath /inheritance:r /grant:r ($me + ":F") | Out-Null

    $phones = Read-Host "Do you use headphones on this machine? (y/n)"
    if ($phones -match '^[yY]') { $barge = "speech" } else { $barge = "wake" }
    if ($Gpu) { $stt = "auto" } else { $stt = "cpu" }
    $toml = @"
[link]
url = "ws://127.0.0.1:18765/ws/device"
device_id = "$Role"
role = "$Role"

[tunnel]
host = "$addr"
port = $port
user = "jarvistunnel"
key = "agent.ssh_key"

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
    Write-Host "Linked. This machine reaches Jarvis through an SSH tunnel to $addr."
    if ($barge -eq "wake") {
        Write-Host "Speakers mode: say 'Hey Jarvis' to stop him mid-sentence (talking over him won't)."
    }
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
