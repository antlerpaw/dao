"""Minimal MCP server over stdio (JSON-RPC 2.0, one message per line).

Implements the subset an MCP client needs here: ``initialize``,
``notifications/initialized``, ``tools/list``, ``tools/call`` and ``ping``.
No extra dependency beyond the standard library.
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from typing import TextIO

from .bridge import Bridge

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

MAX_MCP_LINE_LENGTH = 65536
MAX_JSON_NESTING_DEPTH = 64
MAX_WAKE_MESSAGE_LENGTH = 2000
MAX_WAKE_NICK_LENGTH = 1023


def _clean_text(value: object, label: str, maximum: int, *, empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    value = value.strip()
    if not value and not empty:
        raise ValueError(f"{label} must not be empty")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds maximum length of {maximum}")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{label} must not contain control characters")
    return value


class McpServer:
    def __init__(self, bridge: Bridge) -> None:
        self._bridge = bridge

    async def handle(self, message: dict) -> dict | None:
        """Handle one JSON-RPC message; return the response or None."""
        if not isinstance(message, dict):
            return self._error(None, -32600, "request must be a JSON object")
        if message.get("jsonrpc") != "2.0":
            return self._error(message.get("id"), -32600, "jsonrpc must be '2.0'")
        if "id" not in message and not isinstance(message.get("method"), str):
            return self._error(None, -32600, "notification method must be a string")
        allowed = {"jsonrpc", "id", "method", "params"}
        unknown = set(message) - allowed
        if unknown:
            return self._error(message.get("id"), -32600, f"unknown request field: {sorted(unknown)[0]}")
        method = message.get("method")
        msg_id = message.get("id")
        if not isinstance(method, str) or not method or len(method) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in method):
            return self._error(msg_id, -32600, "method must be a non-empty string of at most 128 characters")
        if "id" in message and not (
            msg_id is None
            or isinstance(msg_id, str)
            or (isinstance(msg_id, (int, float)) and not isinstance(msg_id, bool)
                and (not isinstance(msg_id, float) or math.isfinite(msg_id)))
        ):
            return self._error(None, -32600, "id must be a string, number, or null")
        params = message.get("params", {})
        if not isinstance(params, dict):
            return self._error(msg_id, -32602, "params must be an object")

        if method.startswith("notifications/"):
            if "id" in message:
                return self._error(msg_id, -32600, "notification must not include an id")
            if params:
                return self._error(None, -32602, "notification params are not supported")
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
        unknown = set(params) - {"name", "arguments"}
        if unknown:
            return self._error(msg_id, -32602, f"unknown tools/call field: {sorted(unknown)[0]}")
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return self._error(msg_id, -32602, "tool name must be a non-empty string")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            return self._error(msg_id, -32602, "tool arguments must be an object")
        try:
            if name == "xmpp_ping":
                if args:
                    raise ValueError("xmpp_ping does not accept arguments")
                payload = await self._bridge.ping()
            elif name == "xmpp_status":
                if args:
                    raise ValueError("xmpp_status does not accept arguments")
                payload = self._bridge.status()
            elif name == "xmpp_wake":
                unknown_args = set(args) - {"nick", "message"}
                if unknown_args:
                    raise ValueError(f"unknown xmpp_wake argument: {sorted(unknown_args)[0]}")
                nick = _clean_text(args.get("nick"), "nick", MAX_WAKE_NICK_LENGTH)
                note = args.get("message")
                if note is not None:
                    note = _clean_text(note, "message", MAX_WAKE_MESSAGE_LENGTH, empty=True)
                payload = await self._bridge.wake(
                    nick, note
                )
            else:
                return self._error(msg_id, -32602, f"unknown tool: {name}")
        except ValueError as exc:
            payload = {"ok": False, "error": str(exc)}
            return self._result(
                msg_id,
                {
                    "content": [{"type": "text", "text": json.dumps(payload)}],
                    "isError": True,
                },
            )
        except Exception:
            payload = {"ok": False, "error": "operation failed"}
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
            # Bound the initial read so an untrusted peer cannot make us allocate
            # an arbitrarily large line before applying the frame limit.
            line = await loop.run_in_executor(None, stdin.readline, MAX_MCP_LINE_LENGTH + 2)
            if not line:
                return
            has_newline = line.endswith("\n")
            if not has_newline and len(line) > MAX_MCP_LINE_LENGTH:
                await loop.run_in_executor(None, _discard_line, stdin)
                stdout.write(json.dumps(self._error(None, -32600, "Żądanie przekracza maksymalny rozmiar ramki (65536 bajtów).")) + "\n")
                stdout.flush()
                continue
            line = line.rstrip("\r\n")
            if not line:
                continue
            if len(line.encode("utf-8")) > MAX_MCP_LINE_LENGTH:
                if not has_newline:
                    await loop.run_in_executor(None, _discard_line, stdin)
                stdout.write(json.dumps(self._error(None, -32600, "Żądanie przekracza maksymalny rozmiar ramki (65536 bajtów).")) + "\n")
                stdout.flush()
                continue
            if _exceeds_json_depth(line, MAX_JSON_NESTING_DEPTH):
                stdout.write(json.dumps(self._error(None, -32700, "JSON przekracza maksymalną głębokość zagnieżdżenia (64).")) + "\n")
                stdout.flush()
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                stdout.write(json.dumps(self._error(None, -32700, "invalid JSON")) + "\n")
                stdout.flush()
                continue
            try:
                response = await self.handle(message)
            except Exception:
                response = self._error(None, -32603, "internal error")
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()


def _discard_line(stdin: TextIO) -> None:
    """Consume the remainder of an oversized frame without retaining it."""
    while True:
        chunk = stdin.readline(8192)
        if not chunk or chunk.endswith("\n"):
            return


def _exceeds_json_depth(text: str, maximum: int) -> bool:
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > maximum:
                return True
        elif char in "]}":
            depth -= 1
    return False
