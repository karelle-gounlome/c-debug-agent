"""C debugging agent.

The LLM runs with Ollama. The tools live in the MCP server (mcp_server.py):
this agent connects to it, asks which tools exist, and calls them.
Run from the root of the repository:
    MODEL=llama3.1:8b python agent/loop.py
"""
import asyncio
import json
import os
import re
import sys

import ollama
from mcp import Client, StdioServerParameters

# Model can be changed without editing the code: MODEL=llama3.1:8b python agent/loop.py
MODEL = os.environ.get("MODEL", "llama3.2:3b")
MAX_STEPS = 8
TARGET = "bugs/compile_error/main.c"
SERVER = StdioServerParameters(command=sys.executable, args=["agent/mcp_server.py"])


# ---------- Helpers ----------

def to_ollama_tool(tool):
    """Convert an MCP tool description into the format Ollama expects."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            "parameters": tool.input_schema,
        },
    }


def result_text(result):
    """Join the text parts of an MCP tool result."""
    return "\n".join(part.text for part in result.content if hasattr(part, "text"))


async def run_tool(client, schemas, name, args):
    """Call a tool on the MCP server. Any error is returned as text, never raised."""
    if name not in schemas:
        return "Unknown tool: " + name + ". Available tools: " + ", ".join(schemas) + "."
    try:
        result = await client.call_tool(name, args)
    except Exception as e:
        return "Error: " + str(e)
    text = result_text(result)
    if result.is_error and "validation error" in text:
        # Wrong arguments: say exactly which names are wrong and which are missing
        expected = list(schemas[name].get("properties", {}))
        required = schemas[name].get("required", expected)
        unknown = [a for a in args if a not in expected]
        missing = [a for a in required if a not in args]
        message = "Error: wrong arguments."
        if unknown:
            message += " Unknown: " + ", ".join(unknown) + "."
        if missing:
            message += " Missing: " + ", ".join(missing) + "."
        return message + "\nThe arguments of " + name + " are: " + ", ".join(expected) + "."
    if result.is_error:
        return "Error: " + text
    return text


def parse_text_tool_call(text):
    """Look for a tool call written as JSON inside a text answer.

    Return (name, args) if a valid call is found,
    ("", None) if a call is found but its JSON is invalid,
    None if there is no call in the text.
    """
    match = re.search(r'\{\s*"name"', text)
    if match is None:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[match.start():])
    except json.JSONDecodeError:
        return ("", None)
    name = obj.get("name", "")
    args = obj.get("parameters", obj.get("arguments"))
    if not isinstance(name, str) or not isinstance(args, dict):
        return ("", None)
    return (name, args)


# ---------- Agent loop ----------

async def main():
    async with Client(SERVER) as client:
        # Ask the MCP server which tools exist
        mcp_tools = (await client.list_tools()).tools
        tools = [to_ollama_tool(t) for t in mcp_tools]
        schemas = {t.name: t.input_schema for t in mcp_tools}
        print("Tools from the MCP server:", ", ".join(schemas))

        messages = [
            {"role": "system", "content":
                "You are an agent that fixes C programs. "
                "Do one action at a time. Method: "
                "1) run_test to see the error and its line number, "
                "2) read_file to see the code with line numbers, "
                "3) replace_line to fix only the wrong line, "
                "4) run_test again. "
                "Make the smallest possible fix. Never remove existing functionality. "
                "Stop only when the result is TEST PASSED."},
            {"role": "user", "content": "Fix " + TARGET + " so that its test passes."},
        ]

        for step in range(1, MAX_STEPS + 1):
            r = ollama.chat(model=MODEL, messages=messages, tools=tools)
            messages.append(r.message)
            text = r.message.content or ""

            if r.message.tool_calls:
                calls = [(c.function.name, c.function.arguments) for c in r.message.tool_calls]
            else:
                parsed = parse_text_tool_call(text)
                if parsed is not None and parsed[1] is not None:
                    # The agent wrote a valid tool call as text: run it anyway
                    print("    (tool call found in text)")
                    calls = [parsed]
                else:
                    status = await run_tool(client, schemas, "run_test", {"path": TARGET})
                    if status == "TEST PASSED":
                        print("Agent stopped:", text)
                        break
                    # The agent wants to stop but the test fails: push it back to work
                    print("Agent tried to stop, but:", status.splitlines()[0])
                    print("    agent said:", text[:200])
                    if parsed is not None:
                        hint = ("Your tool call written as text is not valid JSON. "
                                "Use a real tool call instead of text.")
                    else:
                        hint = ("The test still fails. Do not answer with text. "
                                "Call one of the tools: run_test, read_file, replace_line.")
                    messages.append({"role": "user", "content": hint})
                    continue

            for name, args in calls:
                print("[step", step, "]", name, str(args)[:80])
                output = await run_tool(client, schemas, name, args)
                print("    result:", output[:150])
                messages.append({"role": "tool", "content": output, "tool_name": name})

        # Independent check: the test decides, not the LLM
        final = await run_tool(client, schemas, "run_test", {"path": TARGET})
        print("Final check:", final)


asyncio.run(main())
