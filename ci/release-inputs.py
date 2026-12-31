#!/usr/bin/env python3
"""Check Cal distribution inputs before an archive can be built."""
import hashlib
import json
from datetime import date
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ["notices/WOLF-STD"]
LICENCES = {"LICENSE": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
            "LICENSE-TRAINING-DATA": "39d16667f8215642b3e1f6b65c5169dc4ca288c5cef87b17f2c16a0be5a74da3"}


def need(ok, row, why):
    if not ok:
        raise SystemExit(f"FAIL {row}: {why}")


def main():
    got = subprocess.run([sys.executable, "-I", str(ROOT / "ci/test_package.py"), "--version"],
                         capture_output=True, text=True, timeout=15)
    if got.returncode != 0:
        if got.stderr.strip() == "FAIL cal-package: package and CLI version disagree":
            raise SystemExit("FAIL release-version-source: manifest and CLI version disagree")
        raise SystemExit(got.stderr.strip() or "FAIL release-version-source: package metadata check did not finish")
    version = got.stdout.strip()
    print(f"PASS release-version-source {version}")
    log = ROOT / "CHANGELOG.md"
    need(log.is_file(), "release-notes", "missing CHANGELOG.md")
    text = log.read_text()
    headings = re.findall(r"(?m)^## " + re.escape(version) + r"(?=\s|$)[^\n]*$", text)
    match = re.fullmatch(r"## " + re.escape(version) + r" — (\d{4}-\d{2}-\d{2})", headings[0]) if len(headings) == 1 else None
    need(match, "release-notes", "need one dated release section matching the version")
    day = match[1]
    try:
        date.fromisoformat(day)
    except ValueError:
        need(False, "release-notes", "date is not a calendar day")
    notes = text.split(headings[0] + "\n", 1)[1].split("\n## ", 1)[0]
    need(re.search(r"\bexperimental\b", notes, re.I), "release-notes", "release notes must say experimental")
    need("cal export" in notes, "release-notes", "release notes must name cal export")
    print(f"PASS release-notes {day}")
    path = ROOT / ".github/release.json"
    need(path.is_file(), "release-config", "missing .github/release.json")
    cfg = json.loads(path.read_text())
    expected = {"schema": 1, "name": "cal", "experimental": True, "manifest": "wolf.pkg",
                "gate_workflow": ".github/workflows/release-gate.yml", "gate_profile": "full",
                "build": ["tools/build", "--release"], "binaries": {"cal": "target/release/cal"},
                "version_args": ["--version"], "extra_files": ["LICENSE-TRAINING-DATA"], "notices": NOTICES}
    need(all(cfg.get(k) == v for k, v in expected.items()) and not cfg.get("version_exemptions"),
         "release-config", "ship only the release Cal binary and approved distribution files")
    for name, digest in LICENCES.items():
        file = ROOT / name
        need(file.is_file() and not file.is_symlink() and hashlib.sha256(file.read_bytes()).hexdigest() == digest,
             "release-notices", f"{name} differs from the approved text")
    for name in ["README.md", "wolf-toolchain.toml", *NOTICES]:
        file = ROOT / name
        need(file.is_file() and not file.is_symlink() and file.read_bytes().strip(), "release-notices", f"missing or empty {name}")
    readme = (ROOT / "README.md").read_text()
    need("cal export" in readme and "for browsing, not editing" not in readme and "import/export" not in readme,
         "release-readme", "README must describe editing on the screen and cal export")
    print("PASS release-config single-binary experimental distribution-notices")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL release-inputs: {error}")
