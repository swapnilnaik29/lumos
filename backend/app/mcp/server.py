"""Local MCP Server (MCPServer / FastMCP) exposing LUMOS tools at /mcp."""

from __future__ import annotations

import logging
try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - compatibility with mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

from app.mcp.tool_registry import TOOL_FUNCTIONS

logger = logging.getLogger("lumos.mcp.server")

mcp_server = MCPServer(
    name="LUMOS",
    instructions=(
        "Local LUMOS smart desk assistant MCP server exposing alarms, reminders, "
        "to-do tasks, study sessions, Pomodoro timer, posture/attention analytics, "
        "and Raspberry Pi UI navigation."
    ),
)

for _tool_name, _tool_fn in TOOL_FUNCTIONS.items():
    mcp_server.add_tool(_tool_fn, name=_tool_name)

logger.info("Registered %d LUMOS MCP tools on MCPServer", len(TOOL_FUNCTIONS))


def get_mcp_app():
    """Return the ASGI Starlette app for Streamable HTTP MCP transport."""
    return mcp_server.streamable_http_app()
