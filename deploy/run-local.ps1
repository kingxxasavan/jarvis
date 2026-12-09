<#
Runs all of Jarvis on this PC: the core (brain and memory) and the voice agent, then opens the HUD.
Use it while the VPS is down. The agent links straight to the local core (agent.toml), no SSH tunnel.

  First time:  powershell -ExecutionPolicy Bypass -File deploy\run-local.ps1 -Install
  After that:  powershell -ExecutionPolicy Bypass -File deploy\run-local.ps1

-Install also starts the core at every logon (task "Jarvis Core"; the "Jarvis Agent" task already starts
the voice). -NoHud skips opening the HUD window. Logs: logs\core.log and logs\agent.log.
Back to the VPS later: copy agent.vps.toml over agent.toml, then Start-ScheduledTask 'Jarvis Agent'.
#>
param([switch]$Install, [switch]$NoHud)
$ErrorActionPreference = "Stop"

$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$Py = Join-Path $Repo ".venv\Scripts\python.exe"
$PyW = Join-Path $Repo ".venv\Scripts\pythonw.exe"
$CoreLog = Join-Path $Repo "logs\core.log"
$AgentLog = Join-Path $Repo "logs\agent.log"
$Health = "http://127.0.0.1:8765/health"
$Hud = "http://127.0.0.1:8766"

if (-not (Test-Path $Py)) { throw "No .venv here. Run deploy\install-pc.ps1 first." }

# 1. The agent must link to this PC, not the VPS.
$agentToml = Get-Content (Join-Path $Repo "agent.toml") -Raw
if ($agentToml -notmatch 'url = "ws://127\.0\.0\.1:8765/ws/device"' -or $agentToml -match '(?m)^\[tunnel\]') {
    Write-Host "agent.toml still links to the VPS. Set [link] url = `"ws://127.0.0.1:8765/ws/device`" and remove [tunnel]." -ForegroundColor Yellow
    exit 1
}

# 2. Keys. The brain needs at least one AI key: asked only when none is set (typed hidden, saved only in
#    secrets.toml). To add the other one later: .venv\Scripts\python -m jarvis_core.setup_cli
#    The agent's device key is copied into the core's secrets.toml without being shown.
& $Py -c @"
import sys
from pathlib import Path
from jarvis_shared.config import load_secrets
p = Path('secrets.toml')
s = load_secrets(p) if p.exists() else None
sys.exit(0 if s and (s.ollama_api_key or s.nvidia_api_key) else 1)
"@
if ($LASTEXITCODE -ne 0) {
    & $Py -m jarvis_core.setup_cli --secrets secrets.toml --settings settings.toml
}
& $Py -c @"
from pathlib import Path
from jarvis_agent.config import load_agent_config, load_agent_key
from jarvis_core.secrets_file import update_secrets_file
cfg = load_agent_config(Path('agent.toml'))
key = load_agent_key(Path('agent.secrets.toml')).get_secret_value()
update_secrets_file(Path('secrets.toml'), {'device_keys': {cfg.link.device_id: key}})
"@
if ($LASTEXITCODE -ne 0) { throw "Could not copy the device key into secrets.toml." }

# 3. Stop what's running: the agent, a leftover SSH tunnel, an older core.
if (Get-ScheduledTask -TaskName "Jarvis Agent" -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName "Jarvis Agent" -ErrorAction SilentlyContinue
}
Get-CimInstance Win32_Process -Filter "Name='ssh.exe'" |
    Where-Object { $_.CommandLine -match "jarvistunnel" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match "-m jarvis_(core|agent)" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500

# 4. The core, hidden, logging to logs\core.log.
New-Item -ItemType Directory -Force (Join-Path $Repo "logs") | Out-Null
Start-Process -FilePath $PyW -ArgumentList @("-m", "jarvis_core", "--log-file", "`"$CoreLog`"") `
    -WorkingDirectory $Repo -WindowStyle Hidden
Write-Host "Starting the core..."
$health = $null
for ($i = 0; $i -lt 180 -and $null -eq $health; $i++) {  # a cold start (after a reboot) can take over a minute
    Start-Sleep -Seconds 1
    try { $health = Invoke-RestMethod $Health -TimeoutSec 2 } catch { }
}
if ($null -eq $health) {
    Write-Host "The core didn't start. Last lines of logs\core.log:" -ForegroundColor Red
    if (Test-Path $CoreLog) { Get-Content $CoreLog -Tail 20 }
    exit 1
}
Write-Host "Core is up:" ($health | ConvertTo-Json -Depth 4 -Compress)

# 5. Start the core at logon too (-Install).
if ($Install) {
    $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute $PyW `
        -Argument ("-m jarvis_core --log-file `"" + $CoreLog + "`"") -WorkingDirectory $Repo
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $me
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName "Jarvis Core" -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    Write-Host "The core now starts at every logon (task 'Jarvis Core')."
}

# 6. The voice agent.
if (Get-ScheduledTask -TaskName "Jarvis Agent" -ErrorAction SilentlyContinue) {
    Start-ScheduledTask -TaskName "Jarvis Agent"
} else {
    Start-Process -FilePath $PyW -WorkingDirectory $Repo -WindowStyle Hidden `
        -ArgumentList @("-m", "jarvis_agent", "--role", "pc", "--log-file", "`"$AgentLog`"")
}
Write-Host "Voice agent started. Say `"Hey Jarvis`" once the HUD says so."

# 7. The HUD.
if (-not $NoHud) {
    $up = $false
    for ($i = 0; $i -lt 30 -and -not $up; $i++) {
        Start-Sleep -Seconds 1
        try { Invoke-WebRequest $Hud -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true } catch { }
    }
    if ($up) {
        $edge = (Get-Command msedge -ErrorAction SilentlyContinue).Source
        if (-not $edge) {
            $edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
            if (-not (Test-Path $edge)) { $edge = $null }
        }
        if ($edge) { Start-Process -FilePath $edge -ArgumentList "--app=$Hud" }
        else { Start-Process $Hud }
    } else {
        Write-Host "The HUD didn't come up. Last lines of logs\agent.log:" -ForegroundColor Yellow
        if (Test-Path $AgentLog) { Get-Content $AgentLog -Tail 20 }
    }
}
