"""Settings and secrets loading. Secrets are never exported to os.environ."""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, ValidationError


class ConfigError(Exception):
    def __init__(self, message: str, spoken: str) -> None:
        super().__init__(message)
        self.spoken = spoken


class LlmSettings(BaseModel):
    chains: dict[str, list[str]] = Field(default_factory=dict)
    cooldown_s: int = 60


class ServerSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    web: bool = True  # login, setup and status pages; off when devices come in over SSH


class ListenSettings(BaseModel):
    barge_in_ms: int = 250
    follow_up_s: int = 8
    wake_threshold: float = 0.5
    # "speech": talking over Jarvis stops him (headphones). "wake": only "Hey Jarvis" does
    # (speakers, where the mic hears his own voice until Phase 2 adds echo cancelling).
    barge_in: Literal["speech", "wake"] = "speech"


class MemorySettings(BaseModel):
    db_path: str = "data/memory.sqlite"
    pack_dir: str = "memory/memory-pack"


class Settings(BaseModel):
    llm: LlmSettings = Field(default_factory=LlmSettings)
    providers: dict[str, str] = Field(default_factory=dict)
    server: ServerSettings = Field(default_factory=ServerSettings)
    listen: ListenSettings = Field(default_factory=ListenSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)


class Secrets(BaseModel):
    ollama_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None
    device_keys: dict[str, SecretStr] = Field(default_factory=dict)
    web_password_hash: str | None = None
    totp_seed: SecretStr | None = None


def read_toml(path: Path, what: str) -> dict:
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(
            f"{what} file not found: {path}",
            f"I can't find my {what} file, sir. Run setup first.",
        ) from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            f"{what} file is not valid TOML: {exc}",
            f"My {what} file is malformed, sir.",
        ) from None


def load_settings(path: Path) -> Settings:
    data = read_toml(Path(path), "settings")
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(str(exc), "My settings file has invalid values, sir.") from None


def load_secrets(path: Path) -> Secrets:
    data = read_toml(Path(path), "secrets")
    # Empty strings in the example file mean "not set".
    data = {k: v for k, v in data.items() if v != ""}
    try:
        return Secrets.model_validate(data)
    except ValidationError:
        # Do not echo validation detail: it can contain secret values.
        raise ConfigError(
            "secrets file has invalid values", "My secrets file has invalid values, sir."
        ) from None
