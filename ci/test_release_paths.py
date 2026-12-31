#!/usr/bin/env python3
"""Verify release inputs at each checkout and the rehearsal preparation step."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("release.yml", "release-public-smoke.yml", "release-gate.yml", "release-wiring.yml", "release-rehearsal.yml")
CONFIG = ".github/release.json"
HOSTS = ("x86_64-unknown-linux-gnu", "aarch64-apple-darwin")


def need(ok, reason):
    if not ok:
        raise SystemExit(f"FAIL cal-release-paths: {reason}")


def owned(value, executable=False):
    path = PurePosixPath(value)
    need(not path.is_absolute() and ".." not in path.parts and bool(path.parts), f"nonlocal checkout path {value}")
    file = ROOT / path
    need(file.is_file() and not file.is_symlink(), f"missing checkout path {value}")
    if executable:
        need(os.access(file, os.X_OK), f"not executable: {value}")


def text(path):
    owned(path)
    return (ROOT / path).read_text()


def main():
    cfg = json.loads(text(CONFIG))
    for path in (cfg["manifest"], cfg["gate_workflow"], "LICENSE", "README.md", "CHANGELOG.md", "wolf-toolchain.toml", *cfg["extra_files"], *cfg["notices"]):
        owned(path)
    for path in (cfg["build"][0], "tools/fetch-toolchain"):
        owned(path, executable=True)
    for path in ("cal.lu", "ci/check.py", "ci/test_package.py"):
        owned(path)
    need(cfg["binaries"] == {"cal": "target/release/cal"}, "build must produce target/release/cal")
    for name in FILES:
        workflow = text(f".github/workflows/{name}")
        for path in re.findall(r'\bPath\(["\']([^"\']+)["\']\)', workflow):
            owned(path)
        for path in re.findall(r"(?m)^ +config: ([^\s]+)$|--config ([.][^\s]+)", workflow):
            value = next(p for p in path if p)
            owned(value)
            need(value == CONFIG, f"{name} must hand off {CONFIG}, not {value}")
        for path in re.findall(r"(?<![\w./-])((?:ci|tools|golden)/(?:[\w.-]+/)*[\w.-]+)", workflow):
            owned(path)
        for path in re.findall(r"(?m)^ +uses: [.]\/([^\s]+)", workflow):
            owned(path)
            need(path == cfg["gate_workflow"], f"{name} calls an unexpected local gate")
        if name in ("release.yml", "release-public-smoke.yml"):
            need(re.findall(r"(?m)^ +config: ([^\s]+)$", workflow) == [CONFIG], f"{name} must hand off one Cal config")
    rehearsal = text(".github/workflows/release-rehearsal.yml")
    prep = re.search(r"(?m)^        name: derive the tag from the manifest at the exact head\n        run: \|\n((?:^          [^\n]*\n)+)", rehearsal)
    need(prep, "missing exact-head tag preparation step")
    cp = re.search(r"(?m)^          cp (.+) target/release-smoke/$", rehearsal)
    need(cp, "missing rehearsal fixture staging")
    sources = shlex.split(cp[1])
    need(sources == [CONFIG, "ci/release-smoke.py", "golden/screen.py", "golden/screen.out", "golden/feb-2026.out"],
         "clean rehearsal must stage the config, checker and all runtime fixtures")
    for path in sources:
        owned(path)
    store = re.search(r"(?m)^          cp (.+) target/release-smoke/store/$", rehearsal)
    need(store and shlex.split(store[1]) == ["golden/store/events", "golden/store/todos"],
         "clean rehearsal must stage the screen driver's test calendar")
    need(rehearsal.count("name: rehearsal-config") == 2 and rehearsal.count("name: rehearsal-${{ matrix.host }}") == 2 and
         all(rehearsal.count(f"host: {host}") == 2 for host in HOSTS) and
         '--root smoke-work --config release.json' in rehearsal and
         'smoke-work/release-smoke.py "smoke-work/target/download/cal-${TAG#v}-$HOST.tar.gz" smoke-work' in rehearsal,
         "downloaded artifact paths must match the build, config and checker")
    need('target/dist/*.tar.gz\n' in rehearsal and 'target/dist/*.tar.gz.sha256\n' in rehearsal, "archive upload lacks bytes or checksum")
    # Run the actual checked-in shell block using the current committed head.
    # Do not write to the checkout or to any real Actions output file.
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10).strip()
    package = subprocess.check_output([sys.executable, "-I", "ci/test_package.py", "--version"], cwd=ROOT, text=True, timeout=15).strip()
    with tempfile.TemporaryDirectory(prefix="cal-release-prepare-") as temp:
        out = Path(temp) / "output"
        env = {"PATH": str(Path(sys.executable).resolve().parent) + os.pathsep + os.defpath,
               "HOME": temp, "SHELL": "/bin/sh", "SOURCE": commit, "GITHUB_OUTPUT": str(out), "LC_ALL": "C"}
        result = subprocess.run(["/bin/bash", "-e", "-c", "\n".join(line[10:] for line in prep[1].splitlines())],
                                cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
        need(result.returncode == 0 and out.is_file() and out.read_text() == f"tag=v{package}\n",
             f"rehearsal prepare did not derive the tag from {cfg['manifest']}: {result.stderr.strip()}")
    owned("ci/test_release_smoke.py")
    subprocess.run([sys.executable, "-I", "ci/test_release_smoke.py"], cwd=ROOT, check=True, timeout=30)
    print(f"PASS cal-release-paths checkout, artifact paths and prepare tag=v{package}")


if __name__ == "__main__":
    main()
