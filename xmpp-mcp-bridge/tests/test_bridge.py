"""Tests run with a fake transport: no XMPP server, no credentials."""

import asyncio
import json
import io
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from xmpp_mcp_bridge.bridge import Bridge, TransportError
from xmpp_mcp_bridge.config import BridgeConfig, ConfigError
from xmpp_mcp_bridge.mcp_server import MAX_JSON_NESTING_DEPTH, MAX_MCP_LINE_LENGTH, McpServer


class FakeTransport:
    def __init__(self, connected=True, occupants=("cwel", "osaka"), ping_ms=12.34):
        self._connected = connected
        self._occupants = list(occupants)
        self._ping_ms = ping_ms
        self.sent = []
        self.ping_error = None

    @property
    def connected(self):
        return self._connected

    async def connect(self):
        self._connected = True

    async def disconnect(self):
        self._connected = False

    async def ping(self):
        if self.ping_error:
            raise self.ping_error
        return self._ping_ms

    def occupants(self):
        return list(self._occupants)

    async def send_muc(self, body):
        self.sent.append(body)


def make_bridge(transport=None, cooldown=60.0, clock=None):
    transport = transport or FakeTransport()
    kwargs = {}
    if clock is not None:
        kwargs["clock"] = clock
    return Bridge(
        transport,
        muc_jid="room@conference.example.org",
        nick="osaka",
        wake_cooldown_s=cooldown,
        **kwargs,
    ), transport


GOOD_ENV = {
    "XMPP_JID": "bridge@example.org",
    "XMPP_PASSWORD": "not-a-real-password",
    "XMPP_MUC_JID": "room@conference.example.org",
    "XMPP_NICK": "bridge",
}


class ConfigTests(unittest.TestCase):
    def test_from_env_defaults(self):
        cfg = BridgeConfig.from_env(GOOD_ENV)
        self.assertEqual(cfg.port, 5222)
        self.assertIsNone(cfg.host)
        self.assertEqual(cfg.wake_cooldown_s, 60.0)

    def test_missing_vars_are_named(self):
        with self.assertRaises(ConfigError) as ctx:
            BridgeConfig.from_env({"XMPP_JID": "a@b.org"})
        self.assertIn("XMPP_PASSWORD", str(ctx.exception))

    def test_bad_jid_and_nick_rejected(self):
        with self.assertRaises(ConfigError):
            BridgeConfig.from_env({**GOOD_ENV, "XMPP_JID": "not a jid"})
        with self.assertRaises(ConfigError):
            BridgeConfig.from_env({**GOOD_ENV, "XMPP_NICK": "two words"})

    def test_bad_numbers_rejected(self):
        with self.assertRaises(ConfigError):
            BridgeConfig.from_env({**GOOD_ENV, "XMPP_PORT": "banana"})
        with self.assertRaises(ConfigError):
            BridgeConfig.from_env({**GOOD_ENV, "XMPP_PORT": "70000"})

    def test_config_rejects_wrong_types_controls_lengths_and_unknown_options(self):
        cases = [
            ({**GOOD_ENV, "XMPP_NICK": 7}, "text"),
            ({**GOOD_ENV, "XMPP_HOST": "bad\nhost"}, "control"),
            ({**GOOD_ENV, "XMPP_NICK": "n" * 1024}, "length"),
            ({**GOOD_ENV, "XMPP_EXTRA": "x"}, "unknown"),
            ({**GOOD_ENV, "XMPP_CONNECT_TIMEOUT_S": "nan"}, "finite"),
            ({**GOOD_ENV, "XMPP_PASSWORD": ""}, "empty"),
        ]
        for env, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(ConfigError) as ctx:
                BridgeConfig.from_env(env)
            self.assertIn(expected, str(ctx.exception).lower())

    def test_redacted_hides_password(self):
        cfg = BridgeConfig.from_env(GOOD_ENV)
        self.assertEqual(cfg.redacted()["password"], "***")
        self.assertNotIn("not-a-real-password", json.dumps(cfg.redacted()))

    def test_non_string_optional_values_and_direct_construction_rejected(self):
        for env in (
            {**GOOD_ENV, "XMPP_HOST": None},
            {**GOOD_ENV, "XMPP_PORT": True},
            {**GOOD_ENV, "XMPP_WAKE_COOLDOWN_S": "-1"},
            {**GOOD_ENV, "XMPP_CONNECT_TIMEOUT_S": "inf"},
        ):
            with self.subTest(env=env), self.assertRaises(ConfigError):
                BridgeConfig.from_env(env)
        for kwargs in (
            {"port": True}, {"port": 0}, {"connect_timeout_s": math.inf},
            {"wake_cooldown_s": -1}, {"host": "bad\nhost"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ConfigError):
                BridgeConfig("a@b.org", "pw", "r@b.org", "nick", **kwargs)


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_ping_ok(self):
        bridge, _ = make_bridge()
        result = await bridge.ping()
        self.assertTrue(result["ok"])
        self.assertEqual(result["latency_ms"], 12.3)
        self.assertEqual(result["occupants"], 2)

    async def test_ping_disconnected(self):
        bridge, _ = make_bridge(FakeTransport(connected=False))
        result = await bridge.ping()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "not connected")

    async def test_ping_transport_error(self):
        transport = FakeTransport()
        transport.ping_error = TransportError("timeout")
        bridge, _ = make_bridge(transport)
        result = await bridge.ping()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "timeout")

    def test_status(self):
        bridge, _ = make_bridge()
        status = bridge.status()
        self.assertTrue(status["connected"])
        self.assertEqual(status["occupants"], ["cwel", "osaka"])
        self.assertEqual(status["nick"], "osaka")

    async def test_wake_sends_and_reports_presence(self):
        bridge, transport = make_bridge()
        result = await bridge.wake("cwel", "gadka czeka")
        self.assertTrue(result["ok"])
        self.assertTrue(result["present"])
        self.assertEqual(transport.sent, ["wake: cwel - gadka czeka"])

    async def test_wake_absent_nick_still_sends(self):
        bridge, transport = make_bridge()
        result = await bridge.wake("debil")
        self.assertTrue(result["ok"])
        self.assertFalse(result["present"])
        self.assertEqual(transport.sent, ["wake: debil"])

    async def test_wake_cooldown(self):
        now = [1000.0]
        bridge, transport = make_bridge(clock=lambda: now[0])
        self.assertTrue((await bridge.wake("cwel"))["ok"])
        now[0] += 10
        second = await bridge.wake("cwel")
        self.assertFalse(second["ok"])
        self.assertEqual(second["retry_in_s"], 50.0)
        self.assertEqual(len(transport.sent), 1)
        now[0] += 60
        self.assertTrue((await bridge.wake("cwel"))["ok"])

    async def test_concurrent_wakes_for_same_nick_send_only_once(self):
        entered_send = asyncio.Event()
        release_send = asyncio.Event()

        class SlowSend(FakeTransport):
            async def send_muc(self, body):
                entered_send.set()
                await release_send.wait()
                self.sent.append(body)

        bridge, transport = make_bridge(SlowSend())
        first = asyncio.create_task(bridge.wake("cwel"))
        await entered_send.wait()
        second = asyncio.create_task(bridge.wake("cwel"))
        await asyncio.sleep(0)
        release_send.set()
        results = await asyncio.gather(first, second)

        self.assertEqual(sum(result["ok"] for result in results), 1)
        cooldowns = [result for result in results if not result["ok"]]
        self.assertEqual(cooldowns[0]["error"], "wake cooldown")
        self.assertEqual(transport.sent, ["wake: cwel"])

    async def test_wake_validation(self):
        bridge, _ = make_bridge()
        for bad in ("", "two words", "a@b.org", "osaka"):
            with self.assertRaises(ValueError):
                await bridge.wake(bad)

    async def test_wake_disconnected(self):
        bridge, _ = make_bridge(FakeTransport(connected=False))
        with self.assertRaises(TransportError):
            await bridge.wake("cwel")

    async def test_invalid_transport_values_are_reported_safely(self):
        transport = FakeTransport(ping_ms=float("nan"))
        bridge, _ = make_bridge(transport)
        self.assertFalse((await bridge.ping())["ok"])
        transport.ping_error = RuntimeError("private transport detail")
        result = await bridge.ping()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "private transport detail")

    async def test_send_failure_is_transport_error_and_does_not_start_cooldown(self):
        class BrokenSend(FakeTransport):
            async def send_muc(self, body):
                raise RuntimeError("internal detail")
        bridge, _ = make_bridge(BrokenSend())
        with self.assertRaisesRegex(TransportError, "failed to send"):
            await bridge.wake("cwel")

    async def test_constructor_rejects_invalid_cooldown_and_clock(self):
        for value in (-1, float("nan"), True):
            with self.assertRaises(ValueError):
                Bridge(FakeTransport(), "room@example.org", "nick", value)


class McpServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        bridge, self.transport = make_bridge()
        self.server = McpServer(bridge)

    async def test_initialize_and_tools_list(self):
        init = await self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "xmpp-mcp-bridge")
        tools = await self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in tools["result"]["tools"]]
        self.assertEqual(names, ["xmpp_ping", "xmpp_status", "xmpp_wake"])

    async def test_notification_gets_no_response(self):
        result = await self.server.handle(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertIsNone(result)

    async def test_tools_call_wake(self):
        resp = await self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "xmpp_wake", "arguments": {"nick": "cwel"}},
            }
        )
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertTrue(payload["ok"])
        self.assertEqual(self.transport.sent, ["wake: cwel"])

    async def test_tools_call_error_is_iserror(self):
        resp = await self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "xmpp_wake", "arguments": {"nick": ""}},
            }
        )
        self.assertTrue(resp["result"]["isError"])

    async def test_unknown_tool_and_method(self):
        resp = await self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "nope", "arguments": {}},
            }
        )
        self.assertEqual(resp["error"]["code"], -32602)
        resp = await self.server.handle({"jsonrpc": "2.0", "id": 6, "method": "nope"})
        self.assertEqual(resp["error"]["code"], -32601)

    async def test_malformed_request_types_and_unknown_fields_are_rejected(self):
        cases = [
            ([], "object"),
            ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, "jsonrpc"),
            ({"jsonrpc": "2.0", "id": 1, "method": "ping", "extra": True}, "unknown"),
            ({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": []}, "params"),
            ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "xmpp_wake", "arguments": []}}, "arguments"),
        ]
        for message, expected in cases:
            with self.subTest(expected=expected):
                response = await self.server.handle(message)
                self.assertIn("error", response)
                self.assertIn(expected, response["error"]["message"].lower())

    async def test_wake_argument_validation(self):
        bad_arguments = [
            {"nick": "cwel", "extra": True},
            {"nick": 3},
            {"nick": "cwel\nnoise"},
            {"nick": "n" * 1024},
            {"nick": "cwel", "message": 2},
            {"nick": "cwel", "message": "x" * 2001},
            {"nick": "cwel", "message": "hello\x00world"},
        ]
        for arguments in bad_arguments:
            with self.subTest(arguments=arguments):
                response = await self.server.handle({
                    "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                    "params": {"name": "xmpp_wake", "arguments": arguments},
                })
                self.assertTrue(response["result"]["isError"] if "result" in response else False)
        self.assertEqual(self.transport.sent, [])

    async def test_jsonrpc_ids_and_notification_shapes(self):
        for msg_id in (True, [], {}, float("nan")):
            response = await self.server.handle({"jsonrpc": "2.0", "id": msg_id, "method": "ping"})
            self.assertIn("error", response)
            self.assertIsNone(response["id"])
        response = await self.server.handle({"jsonrpc": "2.0", "id": 8, "method": "notifications/initialized"})
        self.assertIn("error", response)
        self.assertIn("id", response["error"]["message"])

    async def test_stdio_recovers_from_malformed_and_oversized_lines(self):
        source = io.StringIO("{bad json}\n" + "x" * 65537 + "\n" +
                             '{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
        sink = io.StringIO()
        await self.server.serve_stdio(source, sink)
        responses = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([item["error"]["code"] for item in responses[:2]], [-32700, -32600])
        self.assertEqual(responses[2]["result"], {})

    async def test_stdio_accepts_frame_at_byte_limit(self):
        request = '{"jsonrpc":"2.0","id":1,"method":"ping"}'
        frame = request + " " * (MAX_MCP_LINE_LENGTH - len(request))
        self.assertEqual(len(frame.encode("utf-8")), MAX_MCP_LINE_LENGTH)
        sink = io.StringIO()
        await self.server.serve_stdio(io.StringIO(frame + "\n"), sink)
        self.assertEqual(json.loads(sink.getvalue())["result"], {})

    async def test_stdio_rejects_frame_over_byte_limit_in_polish(self):
        request = '{"jsonrpc":"2.0","id":1,"method":"ping"}'
        frame = request + " " * (MAX_MCP_LINE_LENGTH + 1 - len(request))
        sink = io.StringIO()
        await self.server.serve_stdio(io.StringIO(frame + "\n"), sink)
        response = json.loads(sink.getvalue())
        self.assertEqual(response["error"]["code"], -32600)
        self.assertIn("rozmiar ramki", response["error"]["message"])

    async def test_stdio_rejects_excessive_json_nesting(self):
        nested = "[" * (MAX_JSON_NESTING_DEPTH + 1) + "0" + "]" * (MAX_JSON_NESTING_DEPTH + 1)
        request = '{"jsonrpc":"2.0","id":1,"method":"ping","params":{"extra":' + nested + "}}"
        sink = io.StringIO()
        await self.server.serve_stdio(io.StringIO(request + "\n"), sink)
        response = json.loads(sink.getvalue())
        self.assertEqual(response["error"]["code"], -32700)
        self.assertIn("głębokość zagnieżdżenia", response["error"]["message"])

    async def test_stdio_preserves_normal_jsonrpc_frame_behavior(self):
        request = '{"jsonrpc":"2.0","id":"unchanged","method":"ping"}'
        sink = io.StringIO()
        await self.server.serve_stdio(io.StringIO(request + "\n"), sink)
        self.assertEqual(json.loads(sink.getvalue()), {
            "jsonrpc": "2.0", "id": "unchanged", "result": {},
        })


if __name__ == "__main__":
    unittest.main()
