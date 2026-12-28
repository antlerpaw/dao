"""Configuration for the XMPP MCP bridge.

Everything comes from environment variables. Nothing secret lives in the
repository: the password is read from the environment at deploy time and is
never printed (see :meth:`BridgeConfig.redacted`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


class ConfigError(ValueError):
    """Raised when the environment configuration is missing or invalid."""


REQUIRED_VARS = ("XMPP_JID", "XMPP_PASSWORD", "XMPP_MUC_JID", "XMPP_NICK")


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
        missing = [name for name in REQUIRED_VARS if not env.get(name, "").strip()]
        if missing:
            raise ConfigError(
                "missing required environment variables: " + ", ".join(missing)
            )

        jid = env["XMPP_JID"].strip()
        muc_jid = env["XMPP_MUC_JID"].strip()
        nick = env["XMPP_NICK"].strip()
        for label, value in (("XMPP_JID", jid), ("XMPP_MUC_JID", muc_jid)):
            if "@" not in value or " " in value:
                raise ConfigError(f"{label} does not look like a JID: {value!r}")
        if " " in nick or "@" in nick or "/" in nick:
            raise ConfigError(f"XMPP_NICK must be a plain nick, got: {nick!r}")

        try:
            port = int(env.get("XMPP_PORT", "5222"))
            connect_timeout_s = float(env.get("XMPP_CONNECT_TIMEOUT_S", "15"))
            wake_cooldown_s = float(env.get("XMPP_WAKE_COOLDOWN_S", "60"))
        except ValueError as exc:
            raise ConfigError(f"numeric environment variable is invalid: {exc}") from exc
        if not (1 <= port <= 65535):
            raise ConfigError(f"XMPP_PORT out of range: {port}")
        if connect_timeout_s <= 0 or wake_cooldown_s < 0:
            raise ConfigError("timeouts must be positive (cooldown may be 0)")

        host = env.get("XMPP_HOST", "").strip() or None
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
