#!/bin/bash
# Starts the server and, unless MEDIA_MCP=0 in .env, the MCP server for agents next to it.
cd "$(dirname "$0")"
set -a; source .env; set +a
MCP=../mcp_server
if [ "${MEDIA_MCP:-1}" != "0" ] && [ -x "$MCP/.venv/bin/python" ]; then
    "$MCP/.venv/bin/python" "$MCP/llms_mcp.py" --transport streamable-http &
    trap 'kill $! 2>/dev/null' EXIT
fi
.venv/bin/python server.py
