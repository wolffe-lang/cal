#!/usr/bin/env python3
"""Check that CI executes both hosts and treats a silent skip as red."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
JOBS = ("plan", "linux", "macos")
HOSTS = {"linux": ("ubuntu-24.04", "x86_64-unknown-linux-gnu"),
         "macos": ("macos-15", "aarch64-apple-darwin")}


def need(ok, row, why):
    if not ok:
        raise SystemExit(f"FAIL {row}: {why}")


def wiring():
    row = "cal-ci-wiring"
    wf = ROOT / ".github/workflows/ci.yml"
    need(wf.is_file(), row, "missing .github/workflows/ci.yml")
    parts = wf.read_text().split("\njobs:\n", 1)
    need(len(parts) == 2 and all(f"  {event}:" in parts[0] for event in
                                 ("pull_request", "push", "workflow_dispatch")), row, "missing CI event or jobs")
    names = re.split(r"(?m)^  ([a-z][a-z0-9-]*):\n", parts[1])[1:]
    blocks = dict(zip(names[::2], names[1::2]))
    need(tuple(names[::2]) == (*JOBS, "tier"), row, "expected one plan, both platforms, and a verdict")
    need("python3 -I ci/test_ci.py" in blocks["plan"] and "the tree under test is" in blocks["plan"],
         row, "plan must check wiring and name the tested tree")
    for key, (runner, host) in HOSTS.items():
        job = blocks[key]
        need(f"runs-on: {runner}" in job and "needs: plan" in job and
             f"python3 -I ci/check.py --host {host}" in job and not re.search(r"(?m)^ +(?:if|continue-on-error):", job),
             row, f"{key} must execute the gate unconditionally on {runner}")
    tier = blocks["tier"]
    need("needs: [plan, linux, macos]" in tier, row, "verdict must depend on plan, linux and macos")
    need("!cancelled()" in tier and "NEEDS: ${{ toJSON(needs) }}" in tier and "python3 -I ci/verdict.py" in tier,
         row, "verdict must check the actual job results after a failure")
    print("PASS cal-ci-wiring plan linux macos tier")


def verdicts():
    env = dict(os.environ)
    good = {name: {"result": "success"} for name in JOBS}
    rows = [("both platforms ran", good, 0),
            ("macOS skipped", {**good, "macos": {"result": "skipped"}}, 1),
            ("Linux failed", {**good, "linux": {"result": "failure"}}, 1),
            ("plan only", {"plan": good["plan"]}, 1),
            ("invalid plan", None, 1)]
    for name, value, expect in rows:
        env["NEEDS"] = json.dumps(value)
        got = subprocess.run([sys.executable, "-I", str(ROOT / "ci/verdict.py")], env=env,
                             capture_output=True, text=True, timeout=10)
        marker = "PASS cal-ci-tier" if expect == 0 else "FAIL cal-ci-tier"
        need(got.returncode == expect and marker in got.stdout, "cal-ci-verdict-test", name)
        print(f"PASS cal-ci-verdict-test {name}")


if __name__ == "__main__":
    wiring()
    verdicts()
