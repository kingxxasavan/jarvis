"""Entry point: python -m jarvis_agent --role pc [--config agent.toml] [--secrets agent.secrets.toml].

With a [tunnel] in agent.toml the agent keeps an SSH tunnel to the server open and links through it.

--no-voice runs only the link (prints what the core sends). --latency N measures the time from
the end of his speech to Jarvis's first sound over N requests, then prints the median.
Install helpers: --fetch-models downloads the wake word models, --check loads every voice model
and says a line, --log-file sends all output to a file (the logon task has no console).
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import statistics
import subprocess
import sys
import time
import traceback
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from jarvis_agent.config import AgentConfig, load_agent_config, load_agent_key
from jarvis_agent.hud import HudLogHandler, StatusHub, serve_hud
from jarvis_agent.link import Link
from jarvis_agent.tray import start_tray
from jarvis_agent.tunnel import Tunnel
from jarvis_shared.config import ConfigError

log = logging.getLogger("jarvis_agent")

READY_LINE = "All systems ready, sir."
SPEAKER_TAIL_S = 0.5  # the device still has this much to play when the queue empties
LOG_MAX_BYTES = 5_000_000
PIPER = "jarvis-high.onnx"
WAKE_DIR = "openwakeword"
WAKE_FILES = ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")


@dataclass(frozen=True)
class VoiceFiles:
    piper: Path
    wake_dir: Path
    custom_wake: Path | None
    vad: Path | None
    turn: Path | None
    whisper: str


def voice_files(models_dir: Path) -> VoiceFiles:
    """The model files to use; the optional ones fall back to built-ins."""
    d = Path(models_dir)
    for f in (d / PIPER, d / f"{PIPER}.json"):
        if not f.exists():
            raise ConfigError(f"voice model missing: {f}",
                              "My voice files are missing, sir. Run the installer again.")
    missing = [f for f in WAKE_FILES if not (d / WAKE_DIR / f).exists()]
    if missing:
        raise ConfigError(f"openwakeword models missing in {d / WAKE_DIR}: {', '.join(missing)}",
                          "My wake word files are missing, sir. Run the installer again.")

    def opt(name: str) -> Path | None:
        return d / name if (d / name).exists() else None

    whisper = d / "whisper-large-v3-turbo"
    return VoiceFiles(
        piper=d / PIPER, wake_dir=d / WAKE_DIR, custom_wake=opt("jarvis.onnx"),
        vad=opt("silero_vad.onnx"), turn=opt("smart-turn-v3.2-cpu.onnx"),
        whisper=str(whisper) if (whisper / "model.bin").exists() else "large-v3-turbo",
    )


def build_voice(cfg: AgentConfig):
    """Load every voice model (slow: run it in a thread). Returns (listener, voice, player)."""
    from jarvis_agent.audio.listener import Listener
    from jarvis_agent.audio.stt import WhisperStt
    from jarvis_agent.audio.turn import SilenceTurn, SmartTurn
    from jarvis_agent.audio.vad import SileroVad
    from jarvis_agent.audio.wake import WakeEngine
    from jarvis_agent.voice.player import Player
    from jarvis_agent.voice.tts import PiperVoice

    files = voice_files(Path(cfg.voice.models_dir))
    voice = PiperVoice(files.piper)
    player = Player()
    wake = WakeEngine.from_dir(files.wake_dir, [files.custom_wake] if files.custom_wake else [])
    vad = SileroVad(files.vad)
    turn = SmartTurn(files.turn) if files.turn else SilenceTurn()
    stt = WhisperStt(files.whisper, device=cfg.voice.stt_device)
    log.info("voice: %s, speech-to-text: %s, turn end: %s", voice.device, stt.device,
             "smart-turn" if files.turn else "silence")
    listener = Listener(
        wake, vad, turn, stt,
        follow_up_s=cfg.listen.follow_up_s, barge_in_ms=cfg.listen.barge_in_ms,
        barge_in=cfg.listen.barge_in, wake_threshold=cfg.listen.wake_threshold,
        playing=lambda: player.is_playing,
    )
    return listener, voice, player


def fetch_models(models_dir: Path, download=None) -> None:
    """Download openWakeWord's "hey jarvis" and its feature models (from its GitHub releases)."""
    if download is None:
        from openwakeword.utils import download_models as download
    download(["hey_jarvis_v0.1"], target_directory=str(Path(models_dir) / WAKE_DIR))


def check(cfg: AgentConfig, build=build_voice, sleep=time.sleep) -> str:
    """Load every voice model and say one line: proves the mic models, voice and speaker work."""
    _listener, voice, player = build(cfg)
    audio, rate = voice.synth(READY_LINE)
    player.play(audio, rate)
    player.wait_done(30)
    sleep(SPEAKER_TAIL_S)  # let the last word come out of the speaker
    player.close()
    return f"voice: {voice.device}"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jarvis_agent")
    p.add_argument("--role", choices=["pc", "lenovo"], help="overrides the config's role")
    p.add_argument("--config", type=Path, default=Path("agent.toml"))
    p.add_argument("--secrets", type=Path, default=Path("agent.secrets.toml"))
    p.add_argument("--no-voice", action="store_true", help="link only, no mic or speaker")
    p.add_argument("--latency", type=int, metavar="N", help="measure N requests, then exit")
    p.add_argument("--fetch-models", action="store_true", help="download the wake word models")
    p.add_argument("--check", action="store_true", help="load the voice models, say a line, exit")
    p.add_argument("--hud-open", action="store_true", help="open the status page in an app window")
    p.add_argument("--no-tray", action="store_true", help="no notification-area icon")
    p.add_argument("--log-file", type=Path, help="write all output here instead of the console")
    return p


def open_hud(port: int) -> None:
    """Open the status page as an app window (Edge), else in the default browser."""
    url = f"http://127.0.0.1:{port}"
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--app={url}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        webbrowser.open(url)


_restart_requested = False


def respawn() -> None:
    """Start the same command line again (the old process has already shut down cleanly)."""
    subprocess.Popen(list(sys.orig_argv), cwd=os.getcwd(), close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


async def _poll_link(link: Link, hub: StatusHub) -> None:
    while True:
        hub.set_server(link.connected, link.last_error)
        await asyncio.sleep(0.5)


def _open_log(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
        path.replace(path.with_name(path.name + ".1"))
    return open(path, "a", encoding="utf-8", buffering=1)


def _helpers(args: argparse.Namespace) -> None:
    cfg = (load_agent_config(args.config) if args.config.exists()
           else AgentConfig.model_validate({"link": {"url": "wss://unset/ws/device"}}))
    if args.fetch_models:
        fetch_models(Path(cfg.voice.models_dir))
        print("Wake word models downloaded.", flush=True)
    if args.check:
        print("Loading the voice models...", flush=True)
        print(check(cfg), flush=True)


async def _link_only(link: Link) -> None:
    while True:
        msg = await link.inbox.get()
        print(f"[server] {msg.model_dump_json()}", flush=True)


async def _watch_latency(loop, runs: int) -> None:
    seen = 0
    print(f"Ask Jarvis {runs} short things. Measuring end of speech to first sound.", flush=True)
    while seen < runs:
        await asyncio.sleep(0.1)
        while seen < len(loop.latencies_ms) and seen < runs:
            print(f"  {seen + 1}: {loop.latencies_ms[seen]:.0f} ms", flush=True)
            seen += 1
    print(f"median: {statistics.median(loop.latencies_ms[:runs]):.0f} ms", flush=True)


async def _amain(args: argparse.Namespace) -> None:
    cfg = load_agent_config(args.config)
    key = load_agent_key(args.secrets)
    role = args.role or cfg.link.role
    voice_loop = None
    hub = StatusHub()
    hud_handler = HudLogHandler(hub)
    logging.getLogger().addHandler(hud_handler)
    hud_server = None
    if cfg.hud.enabled:
        hud_server = await serve_hud(hub, port=cfg.hud.port)
        if hud_server is not None and args.hud_open:
            open_hud(cfg.hud.port)

    main_task = asyncio.current_task()
    loop_ = asyncio.get_running_loop()

    def stop_from_tray(restart: bool) -> None:
        global _restart_requested
        _restart_requested = _restart_requested or restart
        loop_.call_soon_threadsafe(main_task.cancel)  # same clean path as Ctrl+C

    tray = None
    if not args.no_tray:
        tray = start_tray(
            enabled=cfg.tray.enabled, port=cfg.hud.port, hub=hub,
            on_open=lambda: open_hud(cfg.hud.port),
            on_restart=lambda: stop_from_tray(True), on_exit=lambda: stop_from_tray(False))

    def on_notice(text: str) -> None:
        print(f"[notice] {text}", flush=True)
        hub.add_event("notice", text)
        if voice_loop is not None:
            voice_loop.notice(text)

    tunnel = Tunnel(cfg.tunnel) if cfg.tunnel else None
    tunnel_task = asyncio.create_task(tunnel.run()) if tunnel else None
    link = Link(cfg.link.url, cfg.link.device_id, role, key.get_secret_value(), on_notice)
    link_task = asyncio.create_task(link.run())
    poll_task = asyncio.create_task(_poll_link(link, hub))
    mic = None
    try:
        if args.no_voice or not cfg.voice.enabled:
            await _link_only(link)
            return
        from jarvis_agent.audio.mic import Mic
        from jarvis_agent.voice_loop import wire

        print("Loading the voice models...", flush=True)
        hub.set_state("loading")
        listener, voice, player = await asyncio.to_thread(build_voice, cfg)
        voice_loop = wire(link, listener, voice, player, device_id=cfg.link.device_id, hub=hub)
        frames: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        mic = Mic(lambda f: loop.call_soon_threadsafe(frames.put_nowait, (f, time.monotonic())))
        mic.start()
        print('Listening. Say "Hey Jarvis".', flush=True)
        hub.set_state("waiting")
        if args.latency:
            run = asyncio.create_task(voice_loop.run(frames))
            try:
                await _watch_latency(voice_loop, args.latency)
            finally:
                run.cancel()
                await asyncio.gather(run, return_exceptions=True)
        else:
            await voice_loop.run(frames)
    finally:
        hub.set_state("stopped")
        if tray is not None:
            tray.stop()
        poll_task.cancel()
        await asyncio.gather(poll_task, return_exceptions=True)
        if mic is not None:
            mic.close()
        await link.stop()
        await link_task
        if tunnel is not None:
            await tunnel.stop()
            tunnel_task.cancel()  # it may be in a restart wait
            await asyncio.gather(tunnel_task, return_exceptions=True)
        logging.getLogger().removeHandler(hud_handler)
        if hud_server is not None:
            hud_server.close()
            await hud_server.wait_closed()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    saved = sys.stdout, sys.stderr
    stream = _open_log(args.log_file) if args.log_file else None
    if stream is not None:
        sys.stdout = sys.stderr = stream  # pythonw has no console
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        if args.fetch_models or args.check:
            _helpers(args)
        else:
            asyncio.run(_amain(args))
    except ConfigError as exc:
        print(exc.spoken, file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, asyncio.CancelledError):  # Ctrl+C, or Exit/Restart from the tray
        pass
    except Exception:  # under the logon task this file is the only trace
        print("Jarvis agent stopped on an error:", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return 1
    finally:
        if stream is not None:
            sys.stdout, sys.stderr = saved
            stream.close()
    if _restart_requested:
        try:
            respawn()
        except OSError:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
