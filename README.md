# Jarvis

Savan's voice assistant. Three machines:

- **Ubuntu VPS**: the brain, the memory and the website login (`core`).
- **Main PC**: the voice. Wake word, speech-to-text, the Hail mary Jarvis voice (`agent --role pc`).
- **Old Lenovo**: backup voice, takes over when the PC is off (`agent --role lenovo`). Camera comes in Phase 5.

Set them up in that order: server, then PC, then Lenovo.

## 1. The server (Ubuntu VPS)

You need: the VPS, a domain or subdomain for Jarvis (like `jarvis.yourdomain.com`), your free Ollama and
NVIDIA API keys, an authenticator app on your phone, and the memory pack (`memory-pack` folder) on your PC.
The memory pack is private, so it is not in git; keep your copy safe.

1. At your domain registrar, add an **A record** for the subdomain pointing at the VPS's public IP.
2. On the VPS:

   ```bash
   git clone https://github.com/kingxxasavan/jarvis.git
   cd jarvis
   sudo bash server/install.sh
   ```

   It asks for your domain, installs Caddy (HTTPS), uv and Python 3.12, copies the code to `/opt/jarvis`
   and starts the `jarvis-core` service. Along the way:
   - **Memory pack:** it prints an `scp` command. Run it on your PC in PowerShell, in the folder that has
     `memory-pack` in it, then press Enter on the server (or type `skip` and do it later).
   - **Setup, right in the terminal:** pick a password, scan the QR code with your authenticator app (or
     type the key under it), type a code, paste your Ollama and NVIDIA keys (hidden; each one is tested).
   - **Device keys:** it prints a key for the PC and one for the Lenovo, once. Keep the terminal open
     until you've pasted them into the PC and Lenovo installers.

Check it: `https://jarvis.yourdomain.com/status` (log in with password + code). It shows the AI providers,
about 174 facts and the connected machines. Logs: `journalctl -u jarvis-core -f`.

**Update later:** `cd ~/jarvis && git pull && sudo bash server/install.sh` (it remembers the domain).
Your `secrets.toml`, `data/` (memory) and the memory pack in `/opt/jarvis` are kept.
**New key for a machine:** `sudo bash /opt/jarvis/server/pair.sh pc pc` (replaces that machine's old key).

## 2. The main PC (voice)

1. Install [Git](https://git-scm.com/download/win), then in PowerShell:

   ```powershell
   git clone https://github.com/kingxxasavan/jarvis.git
   cd jarvis
   powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1
   ```

2. It installs uv and Python 3.12, the agent, and copies the voice models from
   `C:\Users\patel\Hail mary\backend\models` (and whisper from `C:\Users\patel\Jarvis\models`) into
   `agent\models`. It asks for your Jarvis domain, whether you use headphones, and the PC's device key.
3. It downloads the wake word models, says **"All systems ready, sir."**, and starts Jarvis now and at
   every logon (a Scheduled Task called "Jarvis Agent", no window). Log: `logs\agent.log`.

Say: **"Hey Jarvis, what do you know about Deval?"**

**Headphones or speakers:** with headphones, talking over Jarvis stops him. With speakers the mic hears his
own voice, so only "Hey Jarvis" stops him (Phase 2 adds echo cancelling). Change it any time in
`agent.toml` (`barge_in = "speech"` or `"wake"`) and restart the task.

## 3. The Lenovo (backup voice)

Copy the PC's `agent\models` folder to the Lenovo (USB stick is fine), then:

```powershell
git clone https://github.com/kingxxasavan/jarvis.git
cd jarvis
powershell -ExecutionPolicy Bypass -File deploy\install-pc.ps1 -Role lenovo -ModelsFrom D:\models
```

While the PC is connected the Lenovo stays quiet. When the PC turns off, the Lenovo takes over within about
10 seconds. Speech-to-text runs on its CPU (`small.en`).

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
| New server or key | `deploy\install-pc.ps1 -Reconfigure` |
| Server log | `journalctl -u jarvis-core -f` |
| Restart the server | `sudo systemctl restart jarvis-core` |

## Trouble

- **"The server refused my key"**: run `sudo bash /opt/jarvis/server/pair.sh pc pc` on the server and
  `install-pc.ps1 -Reconfigure` on the PC.
- **He never hears the wake word**: Windows Settings > Privacy > Microphone > allow desktop apps. Check the
  right mic is the Windows default. Look in `logs\agent.log`.
- **Speech-to-text says CPU on the PC**: the GPU libraries failed to load; the log says why. It still works,
  just slower.
- **He stops hearing after the PC wakes from sleep, or after you switch headphones/speakers**: the agent
  doesn't reopen the mic by itself yet. `Stop-ScheduledTask 'Jarvis Agent'; Start-ScheduledTask 'Jarvis Agent'`.
- **He went quiet and stays quiet**: the last lines of `logs\agent.log` say why he stopped. Windows doesn't
  restart him after a crash, so `Start-ScheduledTask 'Jarvis Agent'` (or log off and on).
- **Jarvis says he doesn't have your memory pack**: copy it over (the `scp` line the installer printed)
  and run `sudo bash server/install.sh` again.
- **Setup without the terminal**: open `https://<domain>/setup`; the token is in
  `sudo cat /opt/jarvis/data/setup-token`.
- **HTTPS doesn't work**: the A record isn't pointing at the VPS yet, or ports 80/443 are blocked by the VPS
  provider's firewall.

## For building on it

- `uv sync`, then `uv run pytest -m "not hardware" -q` (the hardware tests need the PC's mic, speakers, GPU).
- Read `CLAUDE.md`, then `docs/CONTEXT.md` and `NEXT-STEPS.md`.
- Secrets live only in `secrets.toml` and `agent.secrets.toml` (git-ignored). Never in env vars, logs or git.
