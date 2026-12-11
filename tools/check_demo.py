"""Check an installed LeakDiff: run the demo, then every compare command it prints.

    python tools/check_demo.py [WORK_DIR]

Run it with the Python that has LeakDiff installed, for example the one in a clean environment
made from a built wheel. It uses that same Python for every command. Standard library only.

It checks that `leakdiff demo` exits 0, that the demo shows its four scenarios, and that each
`leakdiff compare` command the demo prints gives the result and the exit status printed beside it.
It exits 0 if everything agrees and 1 if anything differs.
"""
from __future__ import annotations

import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED = [("safe-change", "PASS", 0), ("new-exposure", "BLOCK", 1), ("lost-evidence", "BLOCK", 1),
            ("incomplete", "INCOMPLETE", 2)]
BESIDE = re.compile(r"^  ([a-z-]+) gives ([A-Z]+), exit ([012]):$")


def _leakdiff(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "leakdiff", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)


def check(work: Path) -> list[str]:
    """Return what went wrong, as sentences. An empty list means the install behaves as documented."""
    problems = []
    version = _leakdiff(["--version"], work)
    print(version.stdout.strip() or "leakdiff --version printed nothing")
    demo = _leakdiff(["demo", "--out", "check-demo"], work)
    if demo.returncode != 0:
        return [f"leakdiff demo exited {demo.returncode}, expected 0"]
    lines = demo.stdout.splitlines()
    if "All data is made up. No model is called and no answers are graded." not in demo.stdout:
        problems.append("the demo does not say that its data is made up and that no model is called")
    printed = []
    for number, line in enumerate(lines[:-1]):
        beside = BESIDE.match(line)
        if beside and lines[number + 1].startswith("    leakdiff compare "):
            printed.append((beside.group(1), beside.group(2), int(beside.group(3)), lines[number + 1].strip()))
    if [entry[:3] for entry in printed] != EXPECTED:
        problems.append(f"the demo printed {[entry[:3] for entry in printed]}, expected {EXPECTED}")
    for name, result, code, command in printed:
        done = _leakdiff(shlex.split(command, posix=False)[1:], work)
        headline = next((line for line in done.stdout.splitlines() if line.startswith("## LeakDiff: ")), "no headline")
        agrees = done.returncode == code and headline.startswith(f"## LeakDiff: {result}")
        print(f"{'ok ' if agrees else 'BAD'} {name}: exit {done.returncode}, {headline[3:]}")
        if not agrees:
            problems.append(f"{name}: expected {result} with exit {code}, got exit {done.returncode} and {headline!r}")
    return problems


def main(argv: list[str]) -> int:
    with tempfile.TemporaryDirectory() as fallback:
        work = Path(argv[1]) if len(argv) > 1 else Path(fallback)
        work.mkdir(parents=True, exist_ok=True)
        problems = check(work)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print("The installed LeakDiff does not behave as documented." if problems
          else "The demo and its four compare commands behave as documented.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
