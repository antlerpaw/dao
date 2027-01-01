"""Core bridge logic: ping / status / wake over an injected transport.

The transport is a small protocol so tests can run against a fake, with no
XMPP server and no credentials. The real transport lives in
:mod:`xmpp_mcp_bridge.slixmpp_transport`.
"""

from __future__ import annotations

import asyncio
import math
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
        if not isinstance(muc_jid, str) or not muc_jid.strip():
            raise ValueError("muc_jid must be non-empty text")
        clean_nick = nick.strip() if isinstance(nick, str) else ""
        if (
            not clean_nick
            or len(clean_nick) > 1023
            or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in clean_nick)
            or any(ch in clean_nick for ch in "@/")
        ):
            raise ValueError("nick must be a valid plain nick of at most 1023 characters")
        if (
            isinstance(wake_cooldown_s, bool)
            or not isinstance(wake_cooldown_s, (int, float))
            or not math.isfinite(wake_cooldown_s)
            or wake_cooldown_s < 0
        ):
            raise ValueError("wake_cooldown_s must be a finite non-negative number")
        if not callable(clock):
            raise ValueError("clock must be callable")
        self._transport = transport
        self._muc_jid = muc_jid.strip()
        self._nick = nick.strip()
        self._wake_cooldown_s = float(wake_cooldown_s)
        self._clock = clock
        self._started_at = clock()
        self._last_wake: dict[str, float] = {}
        # Keep the cooldown check and send atomic. Without this lock, two MCP
        # calls for the same nick can both pass the check before either send
        # finishes and both publish a wake.
        self._wake_lock = asyncio.Lock()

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
        except Exception as exc:
            return {
                "ok": False,
                "connected": True,
                "muc": self._muc_jid,
                "error": str(exc),
            }
        try:
            latency_ms = float(latency_ms)
        except (TypeError, ValueError, OverflowError):
            latency_ms = math.nan
        if not math.isfinite(latency_ms) or latency_ms < 0:
            return {
                "ok": False,
                "connected": True,
                "muc": self._muc_jid,
                "error": "transport returned invalid ping latency",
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
        occupants = self._transport.occupants()
        if not isinstance(occupants, (list, tuple, set)) or any(not isinstance(item, str) for item in occupants):
            occupants = []
        now = self._clock()
        uptime = now - self._started_at
        return {
            "connected": self._transport.connected,
            "muc": self._muc_jid,
            "nick": self._nick,
            "occupants": sorted(occupants),
            "uptime_s": round(max(0.0, uptime), 1) if math.isfinite(uptime) else 0.0,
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

        body = f"wake: {nick}"
        if message:
            body += f" - {message.strip()}"
        async with self._wake_lock:
            now = self._clock()
            if (
                isinstance(now, bool)
                or not isinstance(now, (int, float))
                or not math.isfinite(now)
            ):
                raise TransportError("clock returned an invalid time")
            now = float(now)
            last = self._last_wake.get(nick)
            if last is not None and now - last < self._wake_cooldown_s:
                retry_in = round(self._wake_cooldown_s - (now - last), 1)
                return {
                    "ok": False,
                    "nick": nick,
                    "error": "wake cooldown",
                    "retry_in_s": retry_in,
                }

            try:
                await self._transport.send_muc(body)
            except TransportError:
                raise
            except Exception as exc:
                raise TransportError("failed to send wake message") from exc
            self._last_wake[nick] = now
        occupants = self._transport.occupants()
        present = isinstance(occupants, (list, tuple, set)) and nick in occupants
        return {
            "ok": True,
            "nick": nick,
            "muc": self._muc_jid,
            "present": present,
            "message": body,
        }
