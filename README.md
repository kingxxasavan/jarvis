# Jarvis

Savan's voice assistant. Three machines:

- **Ubuntu VPS**: the brain and the memory (`core`). No website: the PC and Lenovo reach it over SSH.
- **Main PC**: the voice. Wake word, speech-to-text, the Hail mary Jarvis voice (`agent --role pc`).
- **Old Lenovo**: backup voice, takes over when the PC is off (`agent --role lenovo`). Camera comes in Phase 5.

Set them up in that order: server, then PC, then Lenovo.

## 1. The server (Ubuntu VPS)

You need: the VPS (its IP and root login) and your free Ollama and NVIDIA API keys. No domain, no website.

```bash
git clone https://github.com/kingxxasavan/jarvis.git
cd jarvis
sudo bash server/install.sh
```

It installs uv and Python 3.12, copies the code to `/opt/jarvis`, starts the `jarvis-core` service (only on
the server itself, port 8765, nothing open to the internet) and asks for your Ollama and NVIDIA keys (hidden;
each one is tested). That's all it asks. The memory pack comes later from the PC installer, so the server
step never waits for it.

Check it: `curl -s localhost:8765/health` shows the AI providers, the facts (about 174 once the memory pack
is in) and the connected machines. Logs: `journalctl -u jarvis-core -f`.

**Update later:** `cd ~/jarvis && git pull && sudo bash server/install.sh`. Your `secrets.toml`, `data/`
(memory) and the memory pack in `/opt/jarvis` are kept.

## 2. The main PC (voice)

1. Install [Git](https://git-scm.com/download/win), then in PowerShell:

   ```powershell
   git clone https://github.com/kingxxasavan/jarvis.git
   cd jarvis
   powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1
   ```

2. It installs uv and Python 3.12, the agent, and copies the voice models from
   `C:\Users\patel\Hail mary\backend\models` (and whisper from `C:\Users\patel\Jarvis\models`) into
   `agent\models`. Then it links to the server:
   - It asks the server's address (the IP you SSH to, like `162.35.187.227`; add `:port` if SSH isn't on 22)
     and the login (Enter = root). Type the root password when ssh asks, once.
   - It makes a key for this machine (`agent.ssh_key`, only you can read it) that the server lets do one
     thing: reach Jarvis. The agent keeps that SSH tunnel open by itself.
   - If the memory pack is here (`memory\memory-pack`, or `jarvis-memory-pack.zip` in Downloads) it goes
     to the server on the same login. If not, it's skipped.
   - The device key comes back over the same login and is saved, so nothing to copy and paste.
   It also asks whether you use headphones.
3. It downloads the wake word models, says **"All systems ready, sir."**, and starts Jarvis now and at
   every logon (a Scheduled Task called "Jarvis Agent", no window). Log: `logs\agent.log`.

Say: **"Hey Jarvis, what do you know about Deval?"**

**Headphones or speakers:** with headphones, talking over Jarvis stops him. With speakers the mic hears his
own voice, so only "Hey Jarvis" stops him (Phase 2 adds echo cancelling). Change it any time in
`agent.toml` (`barge_in = "speech"` or `"wake"`) and restart the task.

## 3. The Lenovo (backup voice)

Copy the PC's `agent\models` folder to the Lenovo (USB stick is fine), then (same questions as the PC,
the memory pack is already on the server):

```powershell
git clone https://github.com/kingxxasavan/jarvis.git
cd jarvis
powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1 -Role lenovo -ModelsFrom D:\models
```

While the PC is connected the Lenovo stays quiet. When the PC turns off, the Lenovo takes over within about
10 seconds. Speech-to-text runs on its CPU (`small.en`).

## Everything on the PC (local mode, while the VPS is down)

The core runs on the PC too, the agent links to it directly (no SSH tunnel) and the HUD shows whether
Jarvis is listening, what he heard and every error.

```powershell
powershell -ExecutionPolicy Bypass -File deploy\run-local.ps1 -Install
```

- The first time it asks your Ollama and NVIDIA keys (hidden, saved only in `secrets.toml`).
- `-Install` makes the core start at every logon (task "Jarvis Core"). Leave it off to start it only now.
- HUD: http://127.0.0.1:8766 (opens by itself). Logs: `logs\core.log`, `logs\agent.log`.
- The memory pack goes in `memory\memory-pack` (git-ignored).
- `agent.toml` must say `url = "ws://127.0.0.1:8765/ws/device"` with no `[tunnel]`. The VPS settings are
  kept in `agent.vps.toml`: copy that back over `agent.toml` to return to the server.

## Night-one check (Phase 1 done)

1. "Hey Jarvis" wakes it 10 out of 10 times from the desk chair.
2. "What do you know about Deval?" mentions brother, about twenty, college. No symbols read out.
3. "Remember that portraits are at ten am." Then: "When are my portraits?" says ten am.
4. Talk over a long reply (headphones): it stops within about 0.3 s.
5. Pull the network: "I've lost the server, sir. Still trying." once, then "Back online." when it's back.
6. `.venv\Scripts\python scripts\latency.py` (stop the task first): median at most 1500 ms.

## Everyday

| What | Command |
|---|---|
| Stop / start the PC voice | `Stop-ScheduledTask 'Jarvis Agent'` / `Start-ScheduledTask 'Jarvis Agent'` |
| Run it in a window instead (to watch) | `.venv\Scripts\python -m jarvis_agent --role pc` |
| Check voice + speaker only | `.venv\Scripts\python -m jarvis_agent --check` |
| New server or keys | `deploy\install-pc.ps1 -Reconfigure` |
| Server log | `journalctl -u jarvis-core -f` |
| Restart the server | `sudo systemctl restart jarvis-core` |
| Server health | `curl -s localhost:8765/health` (on the server) |

## Trouble

- **"The server refused my key"** or **he can't reach the server**: run `install-pc.ps1 -Reconfigure`
  (`-Role lenovo` on the Lenovo). It makes new keys for that machine. `logs\agent.log` has the ssh error
  lines (`tunnel: ssh: ...`).
- **"ssh not found"**: Windows Settings > System > Optional features > add "OpenSSH Client".
- **He never hears the wake word**: Windows Settings > Privacy > Microphone > allow desktop apps. Check the
  right mic is the Windows default. Look in `logs\agent.log`.
- **Speech-to-text says CPU on the PC**: the GPU libraries failed to load; the log says why. It still works,
  just slower.
- **He stops hearing after the PC wakes from sleep, or after you switch headphones/speakers**: the agent
  doesn't reopen the mic by itself yet. `Stop-ScheduledTask 'Jarvis Agent'; Start-ScheduledTask 'Jarvis Agent'`.
- **He went quiet and stays quiet**: the last lines of `logs\agent.log` say why he stopped. Windows doesn't
  restart him after a crash, so `Start-ScheduledTask 'Jarvis Agent'` (or log off and on).
- **Jarvis says he doesn't have your memory pack**: put `jarvis-memory-pack.zip` in the PC's Downloads and
  run `install-pc.ps1 -Reconfigure`.
- **The PC installer says the server didn't give a device key**: check the IP and the root password, and
  that `sudo bash server/install.sh` has run on the server. If you log in as another user, it needs sudo
  without a password, so use root.

## For building on it

- `uv sync`, then `uv run pytest -m "not hardware" -q` (the hardware tests need the PC's mic, speakers, GPU).
- Read `CLAUDE.md`, then `docs/CONTEXT.md` and `NEXT-STEPS.md`.
- Secrets live only in `secrets.toml` and `agent.secrets.toml` (git-ignored). Never in env vars, logs or git.
