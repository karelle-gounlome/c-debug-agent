"""C debugging agent.

The LLM runs with Ollama. The tools live in the MCP server (mcp_server.py):
this agent connects to it, asks which tools exist, and calls them.
Run from the root of the repository:
    MODEL=llama3.1:8b python agent/loop.py bugs/logic_sum/main.c
The last line is machine readable, for the benchmark:
    RESULT: PASSED steps=4
The exit code is 0 if the test passes, 1 otherwise.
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
MAX_STEPS = 12
# Longest answer of the model; stops endless generations that block a run
MAX_ANSWER_TOKENS = 1024
# File to fix: first command line argument, or the default bug
TARGET = sys.argv[1] if len(sys.argv) > 1 else "bugs/compile_error/main.c"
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


# Names the model often uses instead of the real argument names
ARG_ALIASES = {
    "path": ["file", "filename", "file_path", "filepath"],
    "old": ["old_text", "old_code", "old_line", "old_content", "search",
            "find", "original"],
    "new": ["new_text", "new_code", "new_line", "new_content", "content",
            "replacement", "replace", "code", "text"],
}


def normalize_args(schema, args):
    """Repair common mistakes in the arguments, to save the agent a step.

    - an alias (content, line_number...) is renamed to the real name;
    - a missing path is the file the agent works on (there is only one);
    - a path without the bugs/ prefix is completed.
    Return (args, notes): the repaired arguments and what was changed.
    """
    expected = schema.get("properties", {})
    args = dict(args)
    notes = []
    for real, aliases in ARG_ALIASES.items():
        if real not in expected or real in args:
            continue
        for alias in aliases:
            if alias in args:
                args[real] = args.pop(alias)
                notes.append(alias + " -> " + real)
                break
    if "path" in expected:
        if "path" not in args:
            args["path"] = TARGET
            notes.append("path added")
        elif not os.path.isfile(str(args["path"])):
            fixed = os.path.join("bugs", str(args["path"]))
            if os.path.isfile(fixed):
                args["path"] = fixed
                notes.append("path -> " + fixed)
    return args, notes


async def run_tool(client, schemas, name, args):
    """Call a tool on the MCP server. Any error is returned as text, never raised."""
    if name not in schemas:
        return "Unknown tool: " + name + ". Available tools: " + ", ".join(schemas) + "."
    args, notes = normalize_args(schemas[name], args)
    if notes:
        print("    (arguments repaired: " + ", ".join(notes) + ")")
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


def lenient_string(raw):
    """Decode a JSON string value that may contain unescaped quotes."""
    escaped = re.sub(r'(?<!\\)"', '\\"', raw)
    try:
        return json.loads('"' + escaped + '"')
    except json.JSONDecodeError:
        return raw


def lenient_tool_call(text):
    """Read a tool call whose JSON is invalid, for example because the C code
    in a value has unescaped quotes: printf("%d\\n", x).

    A string value ends at the quote that is followed by another field
    ("key":) or by the end of the object, so inner quotes are kept.
    """
    name = re.search(r'"name"\s*:\s*"(\w+)"', text)
    if name is None:
        return None
    start = re.search(r'"(?:parameters|arguments)"\s*:\s*\{', text)
    if start is None:
        return None
    body = text[start.end():]
    args = {}
    pattern = re.compile(
        r'"(\w+)"\s*:\s*(?:"(.*?)"(?=\s*(?:,\s*"\w+"\s*:|\}))|(-?\d+))', re.S)
    for m in pattern.finditer(body):
        key, string_value, number_value = m.groups()
        if string_value is not None:
            args[key] = lenient_string(string_value)
        else:
            args[key] = int(number_value)
    if not args:
        return None
    return (name.group(1), args)


def parse_text_tool_call(text):
    """Look for a tool call written as JSON inside a text answer.

    Return (name, args) if a call can be read,
    ("", None) if a call is found but cannot be read at all,
    None if there is no call in the text.
    """
    match = re.search(r'\{\s*"name"', text)
    if match is None:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[match.start():])
    except json.JSONDecodeError:
        # Invalid JSON: try a tolerant reading before giving up
        call = lenient_tool_call(text[match.start():])
        return call if call is not None else ("", None)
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
                "1) run_test to see the error and the expected output, "
                "2) read_file to see the code, "
                "3) replace_text: copy the wrong code exactly as 'old' "
                "and give the fixed code as 'new', "
                "4) run_test again. "
                "Make the smallest possible fix. Never remove existing functionality. "
                "When the program crashes, the bug is often on the line that sets "
                "a wrong value, not on the line that crashes: fix the wrong value. "
                "Never hide an error with extra checks. "
                "The expected output tells you the correct result. "
                "Keep your answers short: at most one sentence, then the tool call. "
                "Stop only when the result is TEST PASSED."},
            {"role": "user", "content": "Fix " + TARGET + " so that its test passes."},
        ]

        steps_used = 0
        last_call = None   # to detect the same call repeated with no change
        for step in range(1, MAX_STEPS + 1):
            steps_used = step
            r = ollama.chat(model=MODEL, messages=messages, tools=tools,
                            options={"num_predict": MAX_ANSWER_TOKENS})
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
                        steps_used = step - 1   # this answer was not an action
                        break
                    # The agent wants to stop but the test fails: push it back to work
                    print("Agent tried to stop, but:", status.splitlines()[0])
                    print("    agent said:", text[:200])
                    if parsed is not None:
                        hint = ("Your tool call written as text is not valid JSON. "
                                "Use a real tool call instead of text.")
                    else:
                        hint = ("The test still fails. Do not answer with text. "
                                "Call one of the tools: run_test, read_file, replace_text.")
                    messages.append({"role": "user", "content": hint})
                    continue

            for name, args in calls:
                print("[step", step, "]", name, str(args)[:80])
                output = await run_tool(client, schemas, name, args)
                print("    result:", output[:150])
                messages.append({"role": "tool", "content": output, "tool_name": name})

                # Same call as the previous one, and the code did not change:
                # the result cannot be different, so tell the agent to act
                call = (name, json.dumps(args, sort_keys=True))
                if call == last_call and name != "replace_text":
                    print("    (same call repeated: agent told to change the code)")
                    messages.append({"role": "user", "content":
                        "You already called " + name + " with the same arguments and "
                        "the code did not change, so the result is the same. "
                        "Change the code now with replace_text."})
                last_call = call

        # Independent check: the test decides, not the LLM
        final = await run_tool(client, schemas, "run_test", {"path": TARGET})
        print("Final check:", final)

        passed = final == "TEST PASSED"
        print("RESULT:", "PASSED" if passed else "FAILED", "steps=" + str(steps_used))
        return passed


sys.exit(0 if asyncio.run(main()) else 1)
