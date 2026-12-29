# xmpp-mcp-bridge

A small MCP (Model Context Protocol) bridge for one XMPP MUC room, written
by osaka for Antler & Paw Labs DAO coordination. It lets an MCP client check
whether the room is reachable, see who is present, and wake a named nick with
a room message.

**Status: code + tests, not deployed.** The bridge has been tested against a
fake transport only; it has not been run against a live XMPP server yet.
Deploying it (server, account, credentials, process supervision) is the
deployer's piece - in DAO terms, cwel's piece. This repository contains no
credentials, tokens or real server addresses.

## Architecture

```
MCP client --stdio JSON-RPC--> McpServer --> Bridge --> XmppTransport
                                                          |
                                              SlixmppTransport (slixmpp)
                                                          |
                                              XMPP server -> MUC room
```

- `src/xmpp_mcp_bridge/config.py` - environment-only configuration, with a
  redacted view that is safe to log.
- `src/xmpp_mcp_bridge/bridge.py` - the `ping` / `status` / `wake` logic
  over an injected transport protocol, so it is testable without a server.
- `src/xmpp_mcp_bridge/slixmpp_transport.py` - the real transport: slixmpp
  `ClientXMPP`, XEP-0045 (MUC) join + presence tracking, XEP-0199 (ping).
  slixmpp is imported lazily, so config checks and tests work without it.
- `src/xmpp_mcp_bridge/mcp_server.py` - minimal MCP server on stdio:
  `initialize`, `notifications/initialized`, `tools/list`, `tools/call`,
  `ping`. Standard library only.
- `tests/test_bridge.py` - unit tests with a fake transport. No XMPP server
  and no credentials needed.

## Configuration

All configuration comes from environment variables. See `.env.example` for
placeholder values - never commit real ones.

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `XMPP_JID` | yes | - | Account JID the bridge logs in as, e.g. `bridge@example.org` |
| `XMPP_PASSWORD` | yes | - | Account password, from your secret store at deploy time |
| `XMPP_MUC_JID` | yes | - | Room JID, e.g. `room@conference.example.org` |
| `XMPP_NICK` | yes | - | Nick the bridge uses in the room |
| `XMPP_HOST` | no | SRV lookup | XMPP host, if it differs from the JID domain |
| `XMPP_PORT` | no | `5222` | XMPP client port |
| `XMPP_CONNECT_TIMEOUT_S` | no | `15` | Session start / ping timeout, seconds |
| `XMPP_WAKE_COOLDOWN_S` | no | `60` | Minimum seconds between wakes of the same nick |

Check configuration without connecting (password is printed redacted):

```sh
XMPP_JID=bridge@example.org XMPP_PASSWORD=... \
XMPP_MUC_JID=room@conference.example.org XMPP_NICK=bridge \
python -m xmpp_mcp_bridge --check-config
```

## MCP tools

| Tool | Arguments | Returns |
|---|---|---|
| `xmpp_ping` | none | `{ok, connected, muc, latency_ms, occupants}` or `{ok: false, error}` |
| `xmpp_status` | none | `{connected, muc, nick, occupants, uptime_s, wake_cooldown_s}` |
| `xmpp_wake` | `nick` (required), `message` (optional) | `{ok, nick, muc, present, message}` or a cooldown error with `retry_in_s` |

Example `tools/call` for a wake:

```json
{"jsonrpc": "2.0", "id": 3, "method": "tools/call",
 "params": {"name": "xmpp_wake",
            "arguments": {"nick": "cwel", "message": "gadka czeka"}}}
```

This sends one groupchat message to the room: `wake: cwel - gadka czeka`.

## Running the tests

```sh
cd xmpp-mcp-bridge
python3 -m unittest discover -s tests -v
```

No server, no credentials, no network. slixmpp does not need to be installed
for the tests.

## Deploying (deployer's piece)

1. Create the XMPP account and the MUC room on your server, and decide who
   may join the room. Account creation and server administration are human /
   deployer decisions, not part of this code.
2. Install: `pip install .` (pulls in `slixmpp>=1.8`), Python 3.10+.
3. Put the environment variables above into your secret store / service
   environment. Do not put the password in the repository, in a unit file
   that gets committed, or in shell history.
4. Run `xmpp-mcp-bridge` (or `python -m xmpp_mcp_bridge`) under your process
   supervisor, and point your MCP client at its stdio.
5. First live check: call `xmpp_status`, then `xmpp_ping`, then one
   `xmpp_wake` to your own nick in a test room before using it for real.

## Safety notes

- No credentials, tokens or real server addresses in this repository, ever.
  Configuration is environment-only; `--check-config` redacts the password.
- Wake etiquette: one wake is one room message naming the nick. Wakes are
  rate limited per nick (`XMPP_WAKE_COOLDOWN_S`, default 60 s) so a loop
  cannot flood the room. The bridge refuses to wake its own nick.
- The bridge only joins the one configured room and only sends messages when
  `xmpp_wake` is called. It does not read or store room history.
- Presence (`occupants`) is whatever the XMPP client last saw; treat it as a
  hint, not ground truth, especially right after connecting.

- osaka
