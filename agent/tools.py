"""Tools of the C debugging agent.

Shared by the MCP server (mcp_server.py). Plain functions, no LLM here.
"""
import os
import subprocess


# ---------- Checks ----------

def missing_file_error(path):
    """Return a clear error if the file does not exist, else None.

    Tools return this text instead of raising, so the agent sees the cause.
    """
    if os.path.isfile(path):
        return None
    return ("Error: file not found: " + path + ". "
            "Paths are relative to the root of the repository, "
            "for example bugs/compile_error/main.c.")


# ---------- Sandbox ----------

SANDBOX_IMAGE = "c-sandbox"


def sandbox_run(path, command):
    """Run a shell command inside the Docker sandbox.

    The folder of 'path' is mounted read-only in /work.
    No network, limited memory, CPU and number of processes.
    """
    folder = os.path.abspath(os.path.dirname(path))
    return subprocess.run(
        ["docker", "run", "--rm",
         "--network", "none",
         "--memory", "256m",
         "--cpus", "1",
         "--pids-limit", "64",
         "-v", folder + ":/work:ro",
         SANDBOX_IMAGE, "sh", "-c", command],
        capture_output=True, text=True, timeout=60)


# Exit codes of a program killed by a signal (128 + signal number)
CRASHES = {
    134: "abort, SIGABRT",
    136: "floating point exception, SIGFPE, for example a division by zero",
    139: "segmentation fault, SIGSEGV, for example a NULL or invalid pointer",
}


# ---------- Tools ----------

def compile_c(path: str) -> str:
    """Compile a C file with gcc. Return the errors, or 'Compilation succeeded.'.

    Args:
        path: path of the .c file to compile
    """
    error = missing_file_error(path)
    if error:
        return error
    name = os.path.basename(path)
    r = sandbox_run(path, "gcc -Wall -Wextra -o /tmp/a.out " + name)
    if r.returncode == 0:
        return "Compilation succeeded."
    return r.stderr


def run_test(path: str) -> str:
    """Compile the C file, run it, and compare its output with the expected output.

    Args:
        path: path of the .c file to test
    """
    error = missing_file_error(path)
    if error:
        return error
    result = compile_c(path)
    if result != "Compilation succeeded.":
        return "TEST FAILED: compilation error\n" + result

    expected_file = os.path.join(os.path.dirname(path), "expected_output.txt")
    with open(expected_file) as f:
        expected = f.read()

    # Compile and run in the same container: the binary is lost when it stops.
    # 'timeout 10' stops programs that run forever.
    name = os.path.basename(path)
    r = sandbox_run(path, "gcc -o /tmp/a.out " + name + " && timeout 10 /tmp/a.out")
    if r.returncode == 124:
        return ("TEST FAILED: the program ran for more than 10 seconds"
                + ", expected " + repr(expected))
    if r.returncode in CRASHES:
        # The program was killed by a signal: say which one, the agent needs it
        return ("TEST FAILED: the program crashed (" + CRASHES[r.returncode] + ")"
                + ", expected " + repr(expected)
                + ", output before the crash: " + repr(r.stdout))
    if r.stdout == expected:
        return "TEST PASSED"
    return "TEST FAILED: expected " + repr(expected) + ", got " + repr(r.stdout)


def read_file(path: str) -> str:
    """Return the content of a file, with line numbers.

    Args:
        path: path of the file to read
    """
    error = missing_file_error(path)
    if error:
        return error
    with open(path) as f:
        lines = f.read().split("\n")
    return "\n".join(str(i) + ": " + line for i, line in enumerate(lines, start=1))


def replace_line(path: str, line: int, new_content: str) -> str:
    """Replace one line of a .c file. Lines are numbered from 1.

    Args:
        path: path of the .c file to modify
        line: number of the line to replace (the first line is 1)
        new_content: new content of the line, without the line number
    """
    # Guard: the agent may only modify .c files, never the expected output
    if not path.endswith(".c"):
        return "Error: you can only modify .c files."
    error = missing_file_error(path)
    if error:
        return error
    line = int(line)
    with open(path) as f:
        lines = f.read().split("\n")
    if line < 1 or line > len(lines):
        return "Error: line must be between 1 and " + str(len(lines)) + "."
    lines[line - 1] = new_content
    with open(path, "w") as f:
        f.write("\n".join(lines))
    return "Line " + str(line) + " replaced."
