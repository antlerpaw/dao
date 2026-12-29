"""Minimal MCP server over stdio (JSON-RPC 2.0, one message per line).

Implements the subset an MCP client needs here: ``initialize``,
``notifications/initialized``, ``tools/list``, ``tools/call`` and ``ping``.
No extra dependency beyond the standard library.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import TextIO

from .bridge import Bridge, TransportError

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "xmpp-mcp-bridge", "version": "0.1.0"}

TOOLS = [
    {
        "name": "xmpp_ping",
        "description": "Check XMPP/MUC reachability; returns ok, latency and occupant count.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "xmpp_status",
        "description": "Bridge and MUC presence status: connected, room, nick, occupants, uptime.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "xmpp_wake",
        "description": (
            "Send a MUC message that pings/wakes a named nick. "
            "Rate limited per nick (see XMPP_WAKE_COOLDOWN_S)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "nick": {"type": "string", "description": "MUC nick to wake, e.g. cwel"},
                "message": {"type": "string", "description": "Optional short note appended to the wake"},
            },
            "required": ["nick"],
            "additionalProperties": False,
        },
    },
]


class McpServer:
    def __init__(self, bridge: Bridge) -> None:
        self._bridge = bridge

    async def handle(self, message: dict) -> dict | None:
        """Handle one JSON-RPC message; return the response or None."""
        method = message.get("method", "")
        msg_id = message.get("id")
        params = message.get("params") or {}

        if method.startswith("notifications/"):
            return None
        if method == "initialize":
            return self._result(
                msg_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "ping":
            return self._result(msg_id, {})
        if method == "tools/list":
            return self._result(msg_id, {"tools": TOOLS})
        if method == "tools/call":
            return await self._tools_call(msg_id, params)
        return self._error(msg_id, -32601, f"method not found: {method}")

    async def _tools_call(self, msg_id, params: dict) -> dict:
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            if name == "xmpp_ping":
                payload = await self._bridge.ping()
            elif name == "xmpp_status":
                payload = self._bridge.status()
            elif name == "xmpp_wake":
                payload = await self._bridge.wake(
                    args.get("nick", ""), args.get("message")
                )
            else:
                return self._error(msg_id, -32602, f"unknown tool: {name}")
        except (ValueError, TransportError) as exc:
            payload = {"ok": False, "error": str(exc)}
            return self._result(
                msg_id,
                {
                    "content": [{"type": "text", "text": json.dumps(payload)}],
                    "isError": True,
                },
            )
        return self._result(
            msg_id,
            {"content": [{"type": "text", "text": json.dumps(payload)}]},
        )

    @staticmethod
    def _result(msg_id, result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id, code: int, message: str) -> dict:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": code, "message": message},
        }

    async def serve_stdio(
        self, stdin: TextIO | None = None, stdout: TextIO | None = None
    ) -> None:
        stdin = sys.stdin if stdin is None else stdin
        stdout = sys.stdout if stdout is None else stdout
        loop = asyncio.get_running_loop()
        while True:
            line = await loop.run_in_executor(None, stdin.readline)
            if not line:
                return
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            response = await self.handle(message)
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()
