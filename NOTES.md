# Notes

## Week 1: first agent loop

Model: llama3.2:3b (local, CPU only)
Bug: bugs/compile_error/main.c (missing ';' after 'int x = 42')
Max steps: 8

### Results (baseline)

| Run | Result | Steps | Wasted steps (bad tool arguments) |
|-----|--------|-------|-----------------------------------|
| 1   | PASSED | 8     | 3                                 |
| 2   | FAILED | 8     | 1 + 3 text answers                |
| 3   | PASSED | 7     | 4                                 |
| 4   | FAILED | 8     | 5                                 |

Success rate: 2/4 (50%)

### Diagnosis

The model understands the bug (it finds the missing ';' almost every time).
The problem is malformed tool calls:
- invented arguments: 's', 'f', 'mode', 'test_name'
- missing arguments: 'path', 'content'
- text answers instead of tool calls

### Observations

- The agent cheated: it deleted the code so that it compiles.
  Fix: added run_test, which checks the program output.
- The agent forgot the '#' of #include when rewriting the file.
  Idea: a tool that edits one line instead of rewriting the whole file.
- The agent called tools with wrong arguments and the program crashed.
  Fix: try/except, so the error is sent back to the agent.
- The agent stopped with a text answer while the test still failed.
  Fix: if the agent stops, run the test; if it fails, push it back to work.

### Next ideas

- Try a bigger model (llama3.1:8b), better at tool call formats.
- Add a replace_line tool for small, targeted edits.


## Experiment: Docker sandbox

compile_c and run_test now run inside a Docker container (image c-sandbox):
no network, 256 MB memory, 1 CPU, 64 processes, folder mounted read-only,
programs stopped after 10 seconds.

| Run | Model        | Result | Steps | Bad arguments |
|-----|--------------|--------|-------|---------------|
| 1   | llama3.1:8b  | PASSED | 4     | 1             |
| 2   | llama3.1:8b  | PASSED | 4     | 0             |
| 3   | llama3.1:8b  | PASSED | 5     | 1             |
| 4   | llama3.1:8b  | PASSED | 6     | 1             |

Success rate: 4/4 (100%). Average steps: 4.75.
The sandbox did not reduce reliability.

Observations:
- In run 4 the agent also rewrote line 6, which was correct.
  The test passed, but the fix was not minimal.
  Idea: also measure the number of changed lines.
- The agent always loses the indentation of the lines it replaces.
  Idea: replace_line could keep the original indentation automatically.


## Experiment: MCP server

The tools moved to agent/tools.py and are exposed by an MCP server
(agent/mcp_server.py, mcp 2.3.0). The agent connects to the server,
lists its tools and calls them through MCP.

Problems found and fixed:
- Wrong path (compile_error/main.c): the MCP server hid the real error
  ("Error executing tool read_file") and Docker created a root-owned
  folder. Fix: every tool checks that the file exists and returns
  a clear "file not found" message.
- Regression: a shorter error message ("wrong arguments") removed the name
  of the wrong argument. The agent repeated line_number 5 times and failed.
  Fix: the message now says "Unknown: line_number. Missing: line."
  Lesson: the details of an error message decide if the agent can recover.

| Run | Model        | Result | Steps | Bad arguments |
|-----|--------------|--------|-------|---------------|
| 1   | llama3.1:8b  | PASSED | 5     | 1             |
| 2   | llama3.1:8b  | PASSED | 5     | 1             |
| 3   | llama3.1:8b  | PASSED | 5     | 1             |
| 4   | llama3.1:8b  | PASSED | 4     | 0             |

Success rate: 4/4 (100%). Average steps: 4.75.
Same reliability as before MCP.


## Week 3: first benchmark bugs

Bugs: compile_typo, compile_paren, crash_div_zero, crash_null, logic_sum.

Tooling problems found and fixed (they made the measure wrong):
- Fixes containing quotes, like printf("%d\n", x), were written as invalid
  JSON in the text and ignored. compile_error passed only because its fix
  had no quotes. Fix: tolerant reading of invalid JSON tool calls.
- When the program crashed, run_test did not give the expected output,
  so the agent could not find the right value. Fix: crash and timeout
  messages now include the expected output.
- Rule: every bug must be solvable with the information the agent receives.

First pass (1 run each, llama3.1:8b):
- compile_typo: PASSED, 5 steps
- compile_paren: PASSED, 5 steps
- crash_div_zero: FAILED
- crash_null: FAILED
- logic_sum: FAILED

Agent weaknesses seen (to improve after the full benchmark):
- It fixes the symptom (the line that crashes) instead of the cause
  (the line that sets the wrong value).
- It puts several lines in replace_line and overwrites other code.
- 8 steps is too few when it needs to reason and makes one mistake.
- It always loses the indentation of the lines it replaces.


## Week 3: full benchmark (30 bugs, 1 run each, llama3.1:8b)

| Family        | Passed | Rate |
|---------------|--------|------|
| compile       | 5/9    | 55%  |
| crash/memory  | 4/9    | 44%  |
| logic         | 8/12   | 66%  |
| TOTAL         | 17/30  | 56%  |

Failure analysis (13 failed bugs):
- wrong arguments: 9 bugs
- file not found (missing bugs/ in the path): 5 bugs
- program crashed (cause vs symptom): 5 bugs
- agent tried to stop: 2 bugs
- invalid JSON: 0 (the tolerant reading works)

compile_missing_brace blocked for 15 minutes (endless generation).
Fix: answers limited to 1024 tokens, logs kept on timeout,
MCP server stopped on timeout.

Main lesson: the first problem is wasted steps, not reasoning.


## Week 4: improvements and final measure

Group 1 (repair common argument mistakes, 12 steps): 17/30 -> 20/30 (1 run).
Group 2 (replace_text instead of replace_line, reasoning hints): 23/30 (1 run).
- The model often wrote the right fix on the WRONG LINE NUMBER.
  LLMs count lines badly. Editing by content (old -> new) fixed it,
  like real coding agents do. Indentation is now kept.
Repeated calls: the agent ran run_test 5 times without changing the code,
with long text answers (15 min per run). Fix: detect repeated calls,
ask for short answers. Runs went from 10-15 min to under 1 min.

Final measure (30 bugs x 3 runs, llama3.1:8b):

| Family        | Passed | Rate |
|---------------|--------|------|
| compile       | 23/27  | 85%  |
| logic         | 28/36  | 77%  |
| crash/memory  | 13/27  | 48%  |
| TOTAL         | 64/90  | 71%  |

16 bugs always fixed, 11 sometimes, 3 never
(compile_missing_brace, crash_null_field, mem_double_free).
Main weakness: crashes, where the line that crashes is not the wrong line.
Lesson: one run per bug is not enough (76% with 1 run, 71% with 3 runs).
