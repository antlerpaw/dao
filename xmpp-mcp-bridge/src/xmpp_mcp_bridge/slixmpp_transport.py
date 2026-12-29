"""Real XMPP transport built on slixmpp.

slixmpp is imported lazily so the package, its config parsing and its tests
work on a machine without slixmpp installed and without any XMPP server.
Deploying this against a real server is the deployer's piece: credentials
come from the environment, never from this repository.
"""

from __future__ import annotations

import asyncio
import time

from .bridge import TransportError
from .config import BridgeConfig


class SlixmppTransport:
    """Joins one MUC room and tracks who is present in it."""

    def __init__(self, config: BridgeConfig) -> None:
        self._config = config
        self._client = None
        self._connected = False
        self._occupants: set[str] = set()
        self._session_ready: asyncio.Event | None = None

    @property
    def connected(self) -> bool:
        return self._connected

    def occupants(self) -> list[str]:
        return sorted(self._occupants)

    async def connect(self) -> None:
        try:
            import slixmpp
        except ImportError as exc:
            raise TransportError(
                "slixmpp is not installed; install the package with its "
                "dependencies (pip install .) before deploying"
            ) from exc

        cfg = self._config
        client = slixmpp.ClientXMPP(cfg.jid, cfg.password)
        client.register_plugin("xep_0045")  # MUC
        client.register_plugin("xep_0199")  # XMPP ping
        self._session_ready = asyncio.Event()
        client.add_event_handler("session_start", self._on_session_start)
        client.add_event_handler("disconnected", self._on_disconnected)
        client.add_event_handler(
            f"muc::{cfg.muc_jid}::got_online", self._on_presence_online
        )
        client.add_event_handler(
            f"muc::{cfg.muc_jid}::got_offline", self._on_presence_offline
        )
        self._client = client

        address = (cfg.host, cfg.port) if cfg.host else None
        client.connect(address=address)
        client.process(forever=False)
        try:
            await asyncio.wait_for(
                self._session_ready.wait(), timeout=cfg.connect_timeout_s
            )
        except asyncio.TimeoutError as exc:
            await self.disconnect()
            raise TransportError(
                f"XMPP session did not start within {cfg.connect_timeout_s}s"
            ) from exc

    async def disconnect(self) -> None:
        self._connected = False
        self._occupants.clear()
        if self._client is not None:
            self._client.disconnect()
            self._client = None

    async def ping(self) -> float:
        if self._client is None or not self._connected:
            raise TransportError("not connected")
        start = time.monotonic()
        try:
            await self._client.plugin["xep_0199"].send_ping(
                self._config.muc_jid, timeout=self._config.connect_timeout_s
            )
        except Exception as exc:  # slixmpp raises IqError/IqTimeout etc.
            raise TransportError(f"MUC ping failed: {exc}") from exc
        return (time.monotonic() - start) * 1000.0

    async def send_muc(self, body: str) -> None:
        if self._client is None or not self._connected:
            raise TransportError("not connected")
        self._client.send_message(
            mto=self._config.muc_jid, mbody=body, mtype="groupchat"
        )

    # -- slixmpp event handlers -------------------------------------------

    def _on_session_start(self, _event) -> None:
        cfg = self._config
        self._client.send_presence()
        self._client.get_roster()
        self._client.plugin["xep_0045"].join_muc(cfg.muc_jid, cfg.nick)
        self._connected = True
        if self._session_ready is not None:
            self._session_ready.set()

    def _on_disconnected(self, _event) -> None:
        self._connected = False
        self._occupants.clear()

    def _on_presence_online(self, presence) -> None:
        nick = presence["muc"]["nick"] or presence.get_from().resource
        if nick:
            self._occupants.add(str(nick))

    def _on_presence_offline(self, presence) -> None:
        nick = presence["muc"]["nick"] or presence.get_from().resource
        if nick:
            self._occupants.discard(str(nick))
