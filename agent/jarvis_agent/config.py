"""Agent config: agent.toml (link, tunnel, listen, voice) and agent.secrets.toml (device key)."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, ValidationError

from jarvis_shared.config import ConfigError, ListenSettings, read_toml


class LinkSettings(BaseModel):
    url: str
    device_id: str = "pc"
    role: Literal["pc", "lenovo"] = "pc"


class TunnelSettings(BaseModel):
    """The SSH tunnel to the server: the link goes to 127.0.0.1:local_port, ssh carries it."""
    host: str
    port: int = 22
    user: str = "jarvistunnel"
    key: str = "agent.ssh_key"
    local_port: int = 18765
    remote_port: int = 8765


class VoiceSettings(BaseModel):
    enabled: bool = True
    models_dir: str = "agent/models"
    stt_device: Literal["auto", "cpu"] = "auto"  # "auto" tries the GPU first


class HudSettings(BaseModel):
    """The local status page (http://127.0.0.1:<port>)."""
    enabled: bool = True
    port: int = 8766


class TraySettings(BaseModel):
    """The notification-area icon (open, restart, exit)."""
    enabled: bool = True


class AgentConfig(BaseModel):
    link: LinkSettings
    tunnel: TunnelSettings | None = None
    listen: ListenSettings = Field(default_factory=ListenSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    hud: HudSettings = Field(default_factory=HudSettings)
    tray: TraySettings = Field(default_factory=TraySettings)


def load_agent_config(path: Path) -> AgentConfig:
    data = read_toml(Path(path), "agent config")
    try:
        return AgentConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(
            str(exc), "My agent config has invalid values, sir."
        ) from None


def load_agent_key(path: Path) -> SecretStr:
    data = read_toml(Path(path), "agent secrets")
    key = data.get("key")
    if not isinstance(key, str) or not key:
        raise ConfigError(
            "agent secrets file has no key", "My device key is missing, sir. Run the installer again."
        )
    return SecretStr(key)
