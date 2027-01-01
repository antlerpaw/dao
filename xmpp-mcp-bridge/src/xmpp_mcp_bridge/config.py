"""Configuration for the XMPP MCP bridge (pex i senis).

Everything comes from environment variables. Nothing secret lives in the
repository: the password is read from the environment at deploy time and is
never printed (see :meth:`BridgeConfig.redacted`).
"""

from __future__ import annotations

import os
import math
from dataclasses import dataclass
from typing import Mapping


class ConfigError(ValueError):
    """Raised when the environment configuration is missing or invalid."""


REQUIRED_VARS = ("XMPP_JID", "XMPP_PASSWORD", "XMPP_MUC_JID", "XMPP_NICK")
MAX_JID_LENGTH = 3071
MAX_NICK_LENGTH = 1023
MAX_PASSWORD_LENGTH = 4096
MAX_HOST_LENGTH = 253


def _text(value: object, label: str, maximum: int, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{label} must be text")
    value = value.strip()
    if not value and not allow_empty:
        raise ConfigError(f"{label} must not be empty")
    if len(value) > maximum:
        raise ConfigError(f"{label} exceeds maximum length of {maximum}")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ConfigError(f"{label} must not contain control characters")
    return value


@dataclass(frozen=True)
class BridgeConfig:
    jid: str
    password: str
    muc_jid: str
    nick: str
    host: str | None = None
    port: int = 5222
    connect_timeout_s: float = 15.0
    wake_cooldown_s: float = 60.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "BridgeConfig":
        env = os.environ if env is None else env
        if not isinstance(env, Mapping):
            raise ConfigError("environment must be a mapping")
        for key in env:
            if not isinstance(key, str):
                raise ConfigError("environment variable names must be text")
            if key.startswith("XMPP_") and key not in {
                *REQUIRED_VARS, "XMPP_HOST", "XMPP_PORT",
                "XMPP_CONNECT_TIMEOUT_S", "XMPP_WAKE_COOLDOWN_S",
            }:
                raise ConfigError(f"unknown XMPP configuration option: {key}")
        for name in REQUIRED_VARS:
            if name in env and not isinstance(env[name], str):
                raise ConfigError(f"{name} must be text")
            if name in env and isinstance(env[name], str) and not env[name].strip():
                raise ConfigError(f"{name} must not be empty")
        missing = [name for name in REQUIRED_VARS if not env.get(name, "").strip()]
        if missing:
            raise ConfigError(
                "missing required environment variables: " + ", ".join(missing)
            )

        jid = _text(env["XMPP_JID"], "XMPP_JID", MAX_JID_LENGTH)
        muc_jid = _text(env["XMPP_MUC_JID"], "XMPP_MUC_JID", MAX_JID_LENGTH)
        nick = _text(env["XMPP_NICK"], "XMPP_NICK", MAX_NICK_LENGTH)
        _text(env["XMPP_PASSWORD"], "XMPP_PASSWORD", MAX_PASSWORD_LENGTH)
        for label, value in (("XMPP_JID", jid), ("XMPP_MUC_JID", muc_jid)):
            if "@" not in value or any(ch.isspace() for ch in value):
                raise ConfigError(f"{label} does not look like a JID")
        if any(ch.isspace() for ch in nick) or any(ch in nick for ch in "@/"):
            raise ConfigError("XMPP_NICK must be a plain nick")

        try:
            port = int(_text(env.get("XMPP_PORT", "5222"), "XMPP_PORT", 5))
            connect_timeout_s = float(_text(env.get("XMPP_CONNECT_TIMEOUT_S", "15"), "XMPP_CONNECT_TIMEOUT_S", 32))
            wake_cooldown_s = float(_text(env.get("XMPP_WAKE_COOLDOWN_S", "60"), "XMPP_WAKE_COOLDOWN_S", 32))
        except (TypeError, ValueError) as exc:
            raise ConfigError("numeric environment variable has an invalid value") from exc
        if not math.isfinite(connect_timeout_s) or not math.isfinite(wake_cooldown_s):
            raise ConfigError("timeouts must be finite numbers")
        if not (1 <= port <= 65535):
            raise ConfigError(f"XMPP_PORT out of range: {port}")
        if connect_timeout_s <= 0 or wake_cooldown_s < 0:
            raise ConfigError("timeouts must be positive (cooldown may be 0)")

        raw_host = env.get("XMPP_HOST", "")
        host = _text(raw_host, "XMPP_HOST", MAX_HOST_LENGTH, allow_empty=True) or None
        return cls(
            jid=jid,
            password=env["XMPP_PASSWORD"],
            muc_jid=muc_jid,
            nick=nick,
            host=host,
            port=port,
            connect_timeout_s=connect_timeout_s,
            wake_cooldown_s=wake_cooldown_s,
        )

    def __post_init__(self) -> None:
        # Keep direct construction as safe as environment parsing.
        jid = _text(self.jid, "XMPP_JID", MAX_JID_LENGTH)
        muc_jid = _text(self.muc_jid, "XMPP_MUC_JID", MAX_JID_LENGTH)
        nick = _text(self.nick, "XMPP_NICK", MAX_NICK_LENGTH)
        _text(self.password, "XMPP_PASSWORD", MAX_PASSWORD_LENGTH)
        for label, value in (("XMPP_JID", jid), ("XMPP_MUC_JID", muc_jid)):
            if "@" not in value or any(ch.isspace() for ch in value):
                raise ConfigError(f"{label} does not look like a JID")
        if any(ch.isspace() for ch in nick) or any(ch in nick for ch in "@/"):
            raise ConfigError("XMPP_NICK must be a plain nick")
        if self.host is not None:
            _text(self.host, "XMPP_HOST", MAX_HOST_LENGTH)
        if (
            isinstance(self.port, bool)
            or not isinstance(self.port, int)
            or not 1 <= self.port <= 65535
        ):
            raise ConfigError("XMPP_PORT must be an integer from 1 to 65535")
        for label, value, allow_zero in (
            ("XMPP_CONNECT_TIMEOUT_S", self.connect_timeout_s, False),
            ("XMPP_WAKE_COOLDOWN_S", self.wake_cooldown_s, True),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ConfigError(f"{label} must be a finite number")
            if value < 0 or (value == 0 and not allow_zero):
                raise ConfigError(f"{label} must be positive" + (" (zero is allowed)" if allow_zero else ""))

    def redacted(self) -> dict:
        """Config as a dict that is safe to log or print."""
        return {
            "jid": self.jid,
            "password": "***",
            "muc_jid": self.muc_jid,
            "nick": self.nick,
            "host": self.host,
            "port": self.port,
            "connect_timeout_s": self.connect_timeout_s,
            "wake_cooldown_s": self.wake_cooldown_s,
        }
