# c-debug-agent

An AI agent that fixes bugs in C programs by itself. It compiles the code,
runs the tests, reads the errors, edits the code and tries again, until the
test passes. Everything runs locally: the LLM with Ollama, the code in a
Docker sandbox, and the tools behind an MCP server.

**Result: 71% of the bugs fixed (64 of 90 runs), on a benchmark of 30 C bugs,
with a small local model (llama3.1:8b) running on a laptop CPU.**

## Results

Benchmark: 30 bugs, 3 runs per bug (90 runs), model llama3.1:8b, no GPU.

| Family         | Fixed      | Rate |
|----------------|------------|------|
| Compilation    | 23 / 27    | 85%  |
| Logic          | 28 / 36    | 77%  |
| Crash / memory | 13 / 27    | 48%  |
| **Total**      | **64 / 90**| **71%** |

On average, a fixed bug takes 5 steps (the minimum is 4: test, read, fix, test).
16 bugs are always fixed, 11 sometimes, 3 never.

### How the score improved

The same model was used from start to end: the gains come from the design of
the agent and of its tools, not from a bigger model.

| Version | Score |
|---------|-------|
| First benchmark, before improvements | 17 / 30 (1 run per bug) |
| + repair of common argument mistakes, 12 steps instead of 8 | 20 / 30 (1 run per bug) |
| + edit by content instead of line number, reasoning hints, repeated-call detection | 23 / 30 (1 run per bug) |
| **Final measure** | **64 / 90 = 71% (3 runs per bug)** |

The details of every experiment are in [NOTES.md](NOTES.md).

## How it works

```mermaid
flowchart LR
    LLM["LLM<br/>llama3.1:8b (Ollama)"] -- "tool calls" --> Agent["Agent loop<br/>agent/loop.py"]
    Agent -- "conversation + tool results" --> LLM
    Agent -- "MCP (stdio)" --> Server["MCP server<br/>agent/mcp_server.py"]
    Server --> Tools["Tools<br/>compile_c, run_test,<br/>read_file, replace_text"]
    Tools -- "gcc + run" --> Sandbox["Docker sandbox<br/>no network, 256 MB, read-only,<br/>programs stopped after 10 s"]
```

The agent loop is written by hand, without an agent framework:

1. The LLM receives the task, the conversation so far and the list of tools.
2. It asks for a tool call, for example `run_test` or `replace_text`.
3. The agent runs the tool through the MCP server and adds the result to the conversation.
4. This repeats until the test passes, or after 12 steps.
5. A final test decides the result: the agent is never trusted on its word.

### Tools

| Tool | What it does |
|------|--------------|
| `compile_c` | Compiles the file with gcc in the sandbox and returns the errors |
| `run_test` | Compiles, runs the program and compares its output with the expected output. Reports crashes (SIGSEGV, SIGFPE...) and timeouts |
| `read_file` | Returns the code with line numbers |
| `replace_text` | Replaces a piece of code: `old` must appear exactly once in the file |

### Making a small model reliable

A small model makes many mistakes with tools. The agent turns them into
information instead of failures:

- **Errors are messages, never crashes.** A wrong path or a wrong argument is
  sent back to the model with the exact cause and the correct names.
- **Common argument mistakes are repaired** (`content` instead of `new`,
  a missing `path`...).
- **Tool calls written as text** (even with invalid JSON) are detected and run.
- **Edits are made by content, not by line number.** The model often wrote the
  right fix on the wrong line: LLMs count lines badly.
- **Repeated calls are detected**: the agent is told to change the code
  instead of running the same test again.
- **The agent cannot cheat**: it can only modify `.c` files, never the
  expected output, and the final check is done by the test.

## The benchmark

30 small C programs in [bugs/](bugs/), each with one bug and its expected
output. Every bug can be fixed by changing one piece of code, and can be solved
with the information the agent receives.

| Family | Examples |
|--------|----------|
| Compilation (9) | missing `;` or `)`, typo in a name, `.` instead of `->`, missing `}` |
| Crash / memory (9) | NULL pointer, division by zero, infinite loop and recursion, double `free` |
| Logic (12) | off-by-one, wrong operator, `=` instead of `==`, `==` instead of `strcmp` |

## What I learned

- **One run is not enough.** An LLM never answers twice the same way: the score
  was 76% with 1 run per bug and 71% with 3 runs.
- **Tool design matters more than model size.** The success rate grew from 56%
  to 71% with the same model.
- **An agent can only fix what it sees.** Each time an error message hid the
  real cause, the agent failed.
- **A passing test is the only proof.** Early versions "fixed" bugs by deleting
  the code: the test caught it.
- **The line that crashes is not always the wrong line.** This is the main
  weakness left: crash bugs are fixed only 48% of the time.

## Run it

Requirements: Linux, Python 3.12, Docker, [Ollama](https://ollama.com).

```bash
git clone https://github.com/karelle-gounlome/c-debug-agent.git
cd c-debug-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ollama pull llama3.1:8b
docker build -t c-sandbox sandbox/
```

Fix one bug:

```bash
MODEL=llama3.1:8b python agent/loop.py bugs/logic_sum/main.c
git checkout -- bugs/logic_sum/main.c   # put the bug back
```

Run the benchmark (results in `results/`):

```bash
MODEL=llama3.1:8b python agent/bench.py --runs 3
```

## Project structure

```
agent/
  loop.py          agent loop (LLM + MCP client)
  tools.py         the tools and the Docker sandbox
  mcp_server.py    MCP server that exposes the tools
  mcp_check.py     checks the MCP server without any LLM
  bench.py         benchmark on all the bugs
bugs/              30 buggy C programs with their expected output
sandbox/           Dockerfile of the sandbox (gcc, valgrind, gdb)
examples/          first steps: first LLM call, first tool call
results/final/     results of the final benchmark
NOTES.md           journal of every experiment
```

## Limits and next steps

- Crash bugs are the weak point (48%). Ideas: give the agent `gdb` and
  `valgrind` as tools, so it can find where a wrong value comes from.
- Only one-file, one-fix bugs so far. Next: bugs that need several edits.
- Compare with bigger models, for example through an API.

## License

MIT

## Demo

The agent fixes a classic C bug (strings compared with `==` instead of
`strcmp`) in 4 steps: test, read, fix, test.

[![Demo of the agent](https://asciinema.org/a/eNaOaLK7rkwMpeca.svg)](https://asciinema.org/a/eNaOaLK7rkwMpeca)
