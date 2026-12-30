#!/usr/bin/env python3
"""Run pinned Cal builds, command goldens and real PTY tests in isolation."""
import argparse
from collections import Counter
from contextlib import contextmanager
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HOSTS = {("Linux", "x86_64"): "x86_64-unknown-linux-gnu", ("Darwin", "arm64"): "aarch64-apple-darwin"}
UNIT_PREFIX = re.compile(r"(?m)^fn (test_[A-Za-z0-9_]+)\(")


class Refused(Exception):
    pass


def need(ok, reason):
    if not ok:
        raise Refused(reason)


@contextmanager
def step(name):
    print(f"START {name}", flush=True)
    try:
        yield
    except BaseException:
        print(f"END {name} exit=1", flush=True)
        raise
    print(f"END {name} exit=0", flush=True)


def run(argv, cwd, env, timeout, combine=False):
    return subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT if combine else subprocess.PIPE, timeout=timeout)


def output(label, got, want):
    if got == want:
        return
    diff = difflib.unified_diff(want.decode(errors="replace").splitlines(keepends=True),
                                got.decode(errors="replace").splitlines(keepends=True),
                                fromfile="committed", tofile="observed")
    for line in diff:
        print(line, end="")
    raise Refused(f"{label}: expected {len(want)} bytes, got {len(got)} bytes")


def fail_output(result, label):
    if result.returncode == 0:
        return
    for stream in (result.stdout, result.stderr):
        if stream:
            print(stream.decode(errors="replace"), end="")
    raise Refused(f"{label}: exit={result.returncode}")


def stage(host, archive, work, env):
    pin = tomllib.loads((ROOT / "wolf-toolchain.toml").read_text())
    compiler = pin["wolf"]
    name = f"wolf-{compiler['version']}-{host}"
    if archive is None:
        archive = work / f"{name}.tar.gz"
        url = f"https://github.com/{compiler['repo']}/releases/download/v{compiler['version']}/{name}.tar.gz"
        with urllib.request.urlopen(url, timeout=120) as response, archive.open("wb") as dest:
            shutil.copyfileobj(response, dest)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    need(digest == compiler[host], f"Wolf archive SHA-256 {digest} != {compiler[host]}")
    tools = work / "toolchain"
    tools.mkdir()
    with tarfile.open(archive, "r:gz") as bundle:
        entries = bundle.getmembers()
        need(entries and all(Path(m.name).parts[:1] == (name,) for m in entries), "unexpected compiler archive root")
        bundle.extractall(tools, members=entries, filter="data")
    stage_root = tools / name
    std = stage_root / "std"
    wolf = stage_root / "wolf"
    need((stage_root / "libwolf_rt.a").is_file() and wolf.is_file() and os.access(wolf, os.X_OK),
         "the pin did not supply an executable and its runtime archive")
    need((std / "STD-REV").read_text().strip() == pin["std"]["rev"], "bundled standard library differs from the pin")
    env["WOLF_STD"] = str(std)
    result = run([wolf, "--version"], work, env, 25)
    fail_output(result, "Wolf version")
    lines = result.stdout.decode().splitlines()
    need(lines and lines[0] == compiler["version_line"], "executed Wolf banner differs from the pin")
    print(f"PASS cal-toolchain {host} wolf={compiler['version']} std={pin['std']['rev']}", flush=True)
    return wolf


def golden_environment(args_path, env):
    result = dict(env, COLUMNS="80", CAL_WEEK_START="", CAL_DIR="golden/no-store")
    path = args_path.with_suffix(".env")
    for line in path.read_text().splitlines() if path.is_file() else ():
        name, _, value = line.partition("=")
        if name == "CAL_DIR" and value == "golden/store":
            result[name] = value
        elif name == "COLUMNS" and value.isascii() and value.isdecimal():
            result[name] = value
        elif name == "CAL_WEEK_START" and value in ("", "monday", "sunday"):
            result[name] = value
        else:
            raise Refused(f"unrecognized fixture environment in {path.name}")
    return result


def golden_result(scenario):
    transcript = scenario.with_suffix(".out").read_bytes()
    if scenario.stem == "list-not-a-date":
        return 2, b"", transcript
    # pin.sh captured combined streams. A successful store read writes its
    # malformed-record diagnostics before printing the listing. Separate the
    # committed leading diagnostics, not lines from either observed stream.
    lines = transcript.splitlines(keepends=True)
    first_output = next((i for i, line in enumerate(lines) if not line.startswith(b"cal: golden/store/")), len(lines))
    return 0, b"".join(lines[first_output:]), b"".join(lines[:first_output])


def goldens(exe, source, work, env, tier):
    need(source != work and source.is_relative_to(work), "goldens require a disposable source checkout")
    suite = source / "golden"
    scenarios = sorted(suite.glob("*.args"))
    outputs = {path.with_suffix(".out") for path in scenarios} | {suite / "writes.out", suite / "export.out", suite / "screen.out"}
    need(scenarios and outputs == set(suite.glob("*.out")), "golden argument and output census differs")
    for scenario in scenarios:
        status, stdout, stderr = golden_result(scenario)
        result = run([exe, *shlex.split(scenario.read_text())], source, golden_environment(scenario, env), 30)
        need(result.returncode == status, f"{scenario.name}: expected exit={status}, got exit={result.returncode}")
        output(f"{scenario.name} stdout", result.stdout, stdout)
        output(f"{scenario.name} stderr", result.stderr, stderr)
        print(f"PASS cal-golden {tier} {scenario.stem} exit={result.returncode}", flush=True)
    print(f"PASS cal-goldens {tier} cases={len(scenarios)}", flush=True)


def writes(exe, source, work, env, tier):
    home = work / f"writes-{tier}"
    home.mkdir()
    (home / "cal").symlink_to(exe)
    suite = source / "golden"
    result = run(["/bin/sh", suite / "writes.sh"], home, env, 120, combine=True)
    fail_output(result, f"write scenario ({tier})")
    output(f"write scenario ({tier})", result.stdout, (suite / "writes.out").read_bytes())
    store = home / "writes.tmp"
    need({p.name for p in store.iterdir()} == {"events", "todos", "lock"}, "unexpected store temporary file or missing payload")
    print(f"PASS cal-writes {tier} exact-transcript and store-files", flush=True)


def export(exe, source, work, env, tier):
    home = work / f"export-{tier}"
    shutil.copytree(source / "golden", home / "golden")
    (home / "cal").symlink_to(exe)
    result = run(["/bin/sh", home / "golden/export.sh"], home, env, 120, combine=True)
    fail_output(result, f"export scenario ({tier})")
    output(f"export scenario ({tier})", result.stdout, (source / "golden/export.out").read_bytes())
    print(f"PASS cal-export {tier} exact-transcript", flush=True)


def screen(exe, source, work, env, tier):
    suite = source / "golden"
    expected = (suite / "screen.out").read_bytes()
    result = run([sys.executable, "-I", suite / "screen.py", exe], work, env, 150)
    fail_output(result, f"terminal scenario ({tier})")
    output(f"terminal scenario ({tier}) stdout", result.stdout, expected)
    output(f"terminal scenario ({tier}) stderr", result.stderr, b"")
    print(result.stdout.decode(), end="", flush=True)
    print(f"PASS cal-pty {tier} cases={len(expected.splitlines())}", flush=True)


def units(wolf, source, env):
    files = sorted(source.glob("*_test.lu"))
    expected = Counter((path.name, name) for path in files for name in UNIT_PREFIX.findall(path.read_text()))
    need(files and expected and all(n == 1 for n in expected.values()), "invalid unit discovery input")
    result = run([wolf, "test", "--error-limit=0", "--native", "--no-doc", "--json", *(file.name for file in files)], source, env, 1200)
    fail_output(result, "native unit tests")
    records = [json.loads(line) for line in result.stdout.splitlines()]
    rows = [record for record in records if record.get("event") == "test"]
    summaries = [record for record in records if record.get("event") == "summary"]
    observed = Counter((Path(row["file"]).name, row["name"]) for row in rows)
    need(observed == expected and all(row.get("status") == "pass" for row in rows), "unit census or individual result differs")
    need(len(summaries) == 1 and summaries[0].get("schema") == "wolf-test/0" and summaries[0].get("passed") == len(rows) and
         summaries[0].get("stopped_early") is False and
         all(summaries[0].get(key) == 0 for key in ("failed", "rejected", "unsupported", "filtered_out")),
         "unit summary differs from the test rows")
    print(f"PASS cal-unit native files={len(files)} cases={len(rows)}", flush=True)


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--host", required=True, choices=HOSTS.values())
    arg.add_argument("--archive", type=Path, help="verified offline input instead of downloading the pinned compiler")
    opts = arg.parse_args()
    need(HOSTS.get((platform.system(), platform.machine())) == opts.host, f"this machine is not {opts.host}")
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ci-", dir=target) as picked:
        work = Path(picked)
        home, tmp, source = work / "home", work / "tmp", work / "source"
        home.mkdir()
        tmp.mkdir()
        env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(home), TMPDIR=str(tmp), SHELL="/bin/sh",
                   CAL_DIR=str(work / "no-store"), CAL_WEEK_START="", TZ="UTC0", TERM="dumb", LC_ALL="C", COLUMNS="80")
        with step("package"):
            package = run([sys.executable, "-I", ROOT / "ci/test_package.py", "--version"], ROOT, env, 30)
            fail_output(package, "Cal package version")
            version = package.stdout.decode().strip()
            print(f"PASS cal-package source={version} capabilities=env,exec,fs,net", flush=True)
        with step("pty-harness"):
            probe = run([sys.executable, "-I", ROOT / "ci/test_screen_harness.py"], ROOT, env, 45)
            fail_output(probe, "PTY restoration controls")
            print(probe.stdout.decode(), end="", flush=True)
        with step("toolchain"):
            wolf = stage(opts.host, opts.archive, work, env)
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", ".github", "target", "cal", ".lu-cache",
                                                                    "*.provenance", "*.tmp", "__pycache__"))
        for tier in ("native", "release"):
            exe = work / f"cal-{tier}"
            with step(f"build-{tier}"):
                flags = ["--release"] if tier == "release" else []
                result = run([wolf, "build", "--error-limit=0", *flags, "cal.lu", "-o", exe], source, env, 1200)
                fail_output(result, f"{tier} build")
                need(exe.is_file() and os.access(exe, os.X_OK), f"{tier} build didn't produce an executable")
            with step(f"version-{tier}"):
                result = run([exe, "--version"], work, dict(env, TZ="not-a-zone", HOME="", CAL_DIR=""), 30)
                fail_output(result, f"{tier} version")
                output(f"{tier} version stdout", result.stdout, f"cal {version}\n".encode())
                output(f"{tier} version stderr", result.stderr, b"")
                print(f"PASS cal-version {tier} {version}", flush=True)
            with step(f"goldens-{tier}"):
                goldens(exe, source, work, env, tier)
            with step(f"writes-{tier}"):
                writes(exe, source, work, env, tier)
            with step(f"export-{tier}"):
                export(exe, source, work, env, tier)
            with step(f"pty-{tier}"):
                screen(exe, source, work, env, tier)
        with step("unit-native"):
            units(wolf, source, env)
    print(f"PASS cal-ci-baseline {opts.host} commands and PTYs", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (Refused, OSError, ValueError, KeyError, subprocess.SubprocessError, tarfile.TarError, urllib.error.URLError) as error:
        sys.exit(f"FAIL cal-ci: {error}")
