"""Entry point.

    python -m xmpp_mcp_bridge --check-config   # print redacted config, no connect
    python -m xmpp_mcp_bridge                  # connect and serve MCP on stdio
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .bridge import Bridge, TransportError
from .config import BridgeConfig, ConfigError
from .mcp_server import McpServer
from .slixmpp_transport import SlixmppTransport


async def _run(config: BridgeConfig) -> int:
    transport = SlixmppTransport(config)
    bridge = Bridge(
        transport,
        muc_jid=config.muc_jid,
        nick=config.nick,
        wake_cooldown_s=config.wake_cooldown_s,
    )
    try:
        await transport.connect()
    except TransportError as exc:
        print(f"xmpp-mcp-bridge: {exc}", file=sys.stderr)
        return 1
    print(
        f"xmpp-mcp-bridge: connected as {config.nick} in {config.muc_jid}",
        file=sys.stderr,
    )
    try:
        await McpServer(bridge).serve_stdio()
    finally:
        await transport.disconnect()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="xmpp-mcp-bridge")
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="validate environment config and print it redacted, without connecting",
    )
    args = parser.parse_args(argv)
    try:
        config = BridgeConfig.from_env()
    except ConfigError as exc:
        print(f"xmpp-mcp-bridge: {exc}", file=sys.stderr)
        return 2
    if args.check_config:
        print(json.dumps(config.redacted(), indent=2))
        return 0
    return asyncio.run(_run(config))


if __name__ == "__main__":
    raise SystemExit(main())
