"""MCP server that exposes the C debugging tools.

Any MCP client (our agent, or another AI app) can connect to it
and use the tools. Run from the root of the repository:
    python agent/mcp_server.py
"""
from mcp.server.mcpserver import MCPServer

from tools import compile_c, read_file, replace_line, run_test

server = MCPServer("c-debug-tools")

for fn in [compile_c, run_test, read_file, replace_line]:
    server.add_tool(fn)

if __name__ == "__main__":
    # stdio: the client starts this script and talks to it through stdin/stdout
    server.run("stdio")
