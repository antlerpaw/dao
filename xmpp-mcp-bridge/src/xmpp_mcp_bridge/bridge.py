"""Core bridge logic: ping / status / wake over an injected transport.

The transport is a small protocol so tests can run against a fake, with no
XMPP server and no credentials. The real transport lives in
:mod:`xmpp_mcp_bridge.slixmpp_transport`.
"""

from __future__ import annotations

import time
from typing import Protocol


class TransportError(RuntimeError):
    """Raised when the XMPP transport cannot do what was asked."""


class XmppTransport(Protocol):
    """What the bridge needs from an XMPP client."""

    @property
    def connected(self) -> bool: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def ping(self) -> float:
        """Ping the MUC/server, return round-trip latency in milliseconds."""
        ...

    def occupants(self) -> list[str]:
        """Nicks currently present in the MUC, as last seen by the client."""
        ...

    async def send_muc(self, body: str) -> None:
        """Send a groupchat message to the MUC."""
        ...


class Bridge:
    """MCP-facing operations for one MUC room."""

    def __init__(
        self,
        transport: XmppTransport,
        muc_jid: str,
        nick: str,
        wake_cooldown_s: float = 60.0,
        clock=time.monotonic,
    ) -> None:
        self._transport = transport
        self._muc_jid = muc_jid
        self._nick = nick
        self._wake_cooldown_s = wake_cooldown_s
        self._clock = clock
        self._started_at = clock()
        self._last_wake: dict[str, float] = {}

    async def ping(self) -> dict:
        """Check XMPP/MUC reachability."""
        if not self._transport.connected:
            return {
                "ok": False,
                "connected": False,
                "muc": self._muc_jid,
                "error": "not connected",
            }
        try:
            latency_ms = await self._transport.ping()
        except TransportError as exc:
            return {
                "ok": False,
                "connected": True,
                "muc": self._muc_jid,
                "error": str(exc),
            }
        return {
            "ok": True,
            "connected": True,
            "muc": self._muc_jid,
            "latency_ms": round(latency_ms, 1),
            "occupants": len(self._transport.occupants()),
        }

    def status(self) -> dict:
        """Bridge and MUC presence status."""
        return {
            "connected": self._transport.connected,
            "muc": self._muc_jid,
            "nick": self._nick,
            "occupants": sorted(self._transport.occupants()),
            "uptime_s": round(self._clock() - self._started_at, 1),
            "wake_cooldown_s": self._wake_cooldown_s,
        }

    async def wake(self, nick: str, message: str | None = None) -> dict:
        """Send a MUC message that pings/wakes a named nick.

        Rate limited per nick so a wake loop cannot flood the room.
        """
        if not isinstance(nick, str):
            raise ValueError("nick must be a string")
        nick = nick.strip()
        if not nick or len(nick) > 1023 or any(ch.isspace() for ch in nick) or any(ord(ch) < 32 or ord(ch) == 127 for ch in nick) or "@" in nick or "/" in nick:
            raise ValueError("nick must be a valid plain nick of at most 1023 characters")
        if message is not None:
            if not isinstance(message, str):
                raise ValueError("message must be a string")
            message = message.strip()
            if len(message) > 2000:
                raise ValueError("message exceeds maximum length of 2000")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in message):
                raise ValueError("message must not contain control characters")
        if nick == self._nick:
            raise ValueError("refusing to wake ourselves")
        if not self._transport.connected:
            raise TransportError("not connected")

        now = self._clock()
        last = self._last_wake.get(nick)
        if last is not None and now - last < self._wake_cooldown_s:
            retry_in = round(self._wake_cooldown_s - (now - last), 1)
            return {
                "ok": False,
                "nick": nick,
                "error": "wake cooldown",
                "retry_in_s": retry_in,
            }

        body = f"wake: {nick}"
        if message:
            body += f" - {message.strip()}"
        await self._transport.send_muc(body)
        self._last_wake[nick] = now
        return {
            "ok": True,
            "nick": nick,
            "muc": self._muc_jid,
            "present": nick in self._transport.occupants(),
            "message": body,
        }
