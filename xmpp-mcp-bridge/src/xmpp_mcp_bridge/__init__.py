"""XMPP MCP bridge: ping / status / wake for one MUC room, over MCP stdio."""

from .bridge import Bridge, TransportError, XmppTransport
from .config import BridgeConfig, ConfigError

__all__ = [
    "Bridge",
    "BridgeConfig",
    "ConfigError",
    "TransportError",
    "XmppTransport",
]
__version__ = "0.1.0"
