"""Benchmark: run the agent on every bug in bugs/ and summarize the results.

Run from the root of the repository:
    MODEL=llama3.1:8b python agent/bench.py            # 1 run per bug
    MODEL=llama3.1:8b python agent/bench.py --runs 3   # 3 runs per bug
    MODEL=llama3.1:8b python agent/bench.py --only logic_sum crash_null

After each run, the bug is restored with git, so bugs/ must be committed
and unchanged before starting.
Results go to results/<date>_<time>/: one log per run and results.csv.
"""
import argparse
import csv
import os
import signal
import subprocess
import sys
import time

BUGS_DIR = "bugs"
# Seconds for one run of the agent (can be changed: BENCH_TIMEOUT=300 python ...)
TIMEOUT = int(os.environ.get("BENCH_TIMEOUT", 15 * 60))

FAMILIES = {
    "compile": "compile",
    "crash": "crash/memory",
    "mem": "crash/memory",
    "logic": "logic",
    "func": "logic",
    "string": "logic",
}


def family_of(bug):
    """The family is given by the start of the bug name, before the first '_'."""
    return FAMILIES.get(bug.split("_")[0], "other")


def bugs_are_clean():
    """True if bugs/ has no uncommitted change (restoring would erase it)."""
    r = subprocess.run(["git", "status", "--porcelain", BUGS_DIR],
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == ""


def run_agent(bug, log_path):
    """Run the agent on one bug. Return (result, steps, seconds)."""
    target = os.path.join(BUGS_DIR, bug, "main.c")
    start = time.time()
    # -u: no output buffering, so the log is complete even if the run is stopped.
    # New session: on timeout, we can stop the agent AND the MCP server it started.
    proc = subprocess.Popen([sys.executable, "-u", "agent/loop.py", target],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        output, _ = proc.communicate()
        output += "\nBENCH: the agent ran for more than " + str(TIMEOUT) + " seconds"
    seconds = round(time.time() - start)

    with open(log_path, "w") as f:
        f.write(output)

    # The last line of loop.py looks like: RESULT: PASSED steps=4
    result, steps = "ERROR", 0
    for line in output.splitlines():
        if line.startswith("RESULT:"):
            parts = line.split()
            result = parts[1]
            steps = int(parts[2].split("=")[1])

    # Put the bug back, for the next run
    subprocess.run(["git", "checkout", "--", target])
    return result, steps, seconds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1, help="runs per bug")
    parser.add_argument("--only", nargs="*", help="names of the bugs to run")
    args = parser.parse_args()

    if not bugs_are_clean():
        print("bugs/ has uncommitted changes. Commit or restore them first:")
        print("    git status bugs/")
        sys.exit(1)

    bugs = sorted(d for d in os.listdir(BUGS_DIR)
                  if os.path.isfile(os.path.join(BUGS_DIR, d, "main.c")))
    if args.only:
        bugs = [b for b in bugs if b in args.only]

    out_dir = os.path.join("results", time.strftime("%Y-%m-%d_%H-%M"))
    os.makedirs(out_dir, exist_ok=True)
    model = os.environ.get("MODEL", "llama3.2:3b")
    total_runs = len(bugs) * args.runs
    print("Model:", model, "| bugs:", len(bugs), "| runs per bug:", args.runs)
    print("Results in", out_dir, "\n")

    rows = []
    done = 0
    for bug in bugs:
        for run in range(1, args.runs + 1):
            done += 1
            log_path = os.path.join(out_dir, bug + "_run" + str(run) + ".log")
            result, steps, seconds = run_agent(bug, log_path)
            rows.append({"bug": bug, "family": family_of(bug), "run": run,
                         "result": result, "steps": steps, "seconds": seconds})
            print("[" + str(done) + "/" + str(total_runs) + "]",
                  bug.ljust(24), result.ljust(7), "steps=" + str(steps),
                  str(seconds) + "s")

    with open(os.path.join(out_dir, "results.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print_summary(rows, model)


def print_summary(rows, model):
    """Success rate and average steps, by family and in total."""
    print("\nSummary for", model)
    print("family".ljust(14), "passed".rjust(10), "rate".rjust(6), "avg steps".rjust(10))
    families = sorted(set(r["family"] for r in rows))
    for name in families + ["TOTAL"]:
        group = rows if name == "TOTAL" else [r for r in rows if r["family"] == name]
        passed = [r for r in group if r["result"] == "PASSED"]
        rate = 100 * len(passed) // len(group)
        avg = sum(r["steps"] for r in passed) / len(passed) if passed else 0
        print(name.ljust(14), (str(len(passed)) + "/" + str(len(group))).rjust(10),
              (str(rate) + "%").rjust(6), ("%.1f" % avg).rjust(10))

    failed = sorted(set(r["bug"] for r in rows if r["result"] != "PASSED"))
    if failed:
        print("\nBugs with at least one failure:", ", ".join(failed))


if __name__ == "__main__":
    main()
