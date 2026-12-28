#!/usr/bin/env python3
"""Keep Cal's package metadata and its version option in agreement."""
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def need(ok, reason):
    if not ok:
        raise SystemExit(f"FAIL cal-package: {reason}")


def main():
    args = sys.argv[1:]
    need(args in ([], ["--version"]), "expected no arguments or --version")
    manifest = ROOT / "wolf.pkg"
    need(manifest.is_file(), "missing root wolf.pkg")
    pkg = re.sub(r"//[^\n]*", "", manifest.read_text())
    version = re.findall(r'\bversion\s*:\s*"(' + VERSION + r')"', pkg)
    need(len(version) == 1 and re.findall(r'\bname\s*:\s*"([^"\n]+)"', pkg) == ["cal"], "expected one Cal package name and version")
    caps = re.findall(r"\bcapabilities\s*:\s*\[([^\]]*)\]", pkg)
    need(len(caps) == 1 and sorted(c.strip() for c in caps[0].split(",")) == ["env", "exec", "fs", "net"],
         "expected env, exec, fs and net capabilities for the pinned Wolf imports")
    cli = (ROOT / "cal.lu").read_text()
    banner = re.findall(r'"cal (' + VERSION + r')"', cli)
    need(version == banner, "package and CLI version disagree")
    early = re.search(r'\bargs\[0\]\s*==\s*"--version"', cli)
    need(early is not None and 0 < early.start() < cli.find("time.unix_ms()"), "version must not depend on local time or the store")
    pin = tomllib.loads((ROOT / "wolf-toolchain.toml").read_text())
    need(bool(re.fullmatch(r"[0-9a-f]{40}", pin["std"]["rev"])) and
         all(re.fullmatch(r"[0-9a-f]{64}", pin["wolf"][host]) for host in
             ("x86_64-unknown-linux-gnu", "aarch64-apple-darwin")), "missing compiler or standard-library pins")
    print(version[0] if args else f"PASS cal-package source={version[0]} capabilities=env,exec,fs,net")


if __name__ == "__main__":
    main()
