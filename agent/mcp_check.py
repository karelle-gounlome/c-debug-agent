"""Check the MCP server without any LLM.

Starts mcp_server.py, lists its tools, then calls two of them.
Run from the root of the repository:
    python agent/mcp_check.py
"""
import asyncio
import sys

from mcp import Client, StdioServerParameters

SERVER = StdioServerParameters(command=sys.executable, args=["agent/mcp_server.py"])
TARGET = "bugs/compile_error/main.c"


def result_text(result):
    """Join the text parts of a tool result."""
    return "\n".join(part.text for part in result.content if hasattr(part, "text"))


async def main():
    async with Client(SERVER) as client:
        tools = await client.list_tools()
        print("Tools offered by the server:")
        for tool in tools.tools:
            params = ", ".join(tool.input_schema.get("properties", {}))
            print("  -", tool.name + "(" + params + ")")

        print("\nCall read_file:")
        result = await client.call_tool("read_file", {"path": TARGET})
        print(result_text(result))

        print("\nCall run_test:")
        result = await client.call_tool("run_test", {"path": TARGET})
        print(result_text(result).splitlines()[0])


asyncio.run(main())
