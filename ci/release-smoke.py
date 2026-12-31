#!/usr/bin/env python3
"""Check the exact archive layout and exercise its Cal in an empty directory."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


def need(ok, why):
    if not ok:
        raise SystemExit(f"FAIL cal-archive: {why}")


def main():
    # The PTY subprocess runs from a clean directory, not from the caller's.
    archive, fixtures = (Path(arg).resolve() for arg in sys.argv[1:])
    top = archive.name.removesuffix(".tar.gz")
    host = next((h for h in ("x86_64-unknown-linux-gnu", "aarch64-apple-darwin") if top.endswith("-" + h)), None)
    need(host is not None, "unrecognized archive host")
    version = top.removeprefix("cal-").removesuffix("-" + host)
    with tempfile.TemporaryDirectory(prefix="cal-archive-") as tmp:
        work = Path(tmp)
        files = {"cal", "BUILD.json", "THIRD-PARTY-NOTICES", "LICENSE", "LICENSE-TRAINING-DATA", "README.md", "CHANGELOG.md", "wolf-toolchain.toml"}
        with tarfile.open(archive) as bundle:
            entries = bundle.getmembers()
            names = {m.name for m in entries}
            need(names == {top, *(f"{top}/{n}" for n in files)} and len(entries) == len(names), "wrong or duplicated members")
            need(all(m.isdir() if m.name == top else m.isfile() for m in entries), "nonregular archive member")
            bundle.extractall(work, filter="data")
        exe = work / top / "cal"
        env = {"PATH": os.defpath, "HOME": tmp, "SHELL": "/bin/sh", "CAL_DIR": str(work / "store"), "LC_ALL": "C", "TZ": "UTC0", "TERM": "dumb", "COLUMNS": "80"}

        def run(args, expected=None):
            result = subprocess.run([exe, *args], cwd=work, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
            need(result.returncode == 0 and result.stderr == b"", f"{args!r}: bad status or stderr {result.stderr!r}")
            if expected is not None:
                need(result.stdout == expected, f"{args!r}: unexpected stdout {result.stdout!r}")
            return result.stdout

        if host == "x86_64-unknown-linux-gnu":
            linkage = subprocess.check_output(["/usr/bin/readelf", "-hlWd", exe])
            need(b"X86-64" in linkage and b"ld-linux-x86-64.so.2" in linkage and b"[libc.so.6]" in linkage, "not GNU x86-64")
        else:
            linkage = subprocess.check_output(["/usr/bin/file", "-b", exe])
            need(linkage.startswith(b"Mach-O 64-bit executable arm64"), "not native Darwin arm64")
        print(f"PASS cal-archive-members-linkage {host}")
        run(["--version"], f"cal {version}\n".encode())
        run(["-d", "2026-11-10", "-m", "2", "2026"], (fixtures / "feb-2026.out").read_bytes())
        run(["add", "2026-11-12", "dentist"], b"added line 1: 2026-11-12 dentist\n")
        run(["list", "2026-11-12"], b"Thu 2026-11-12\n    1  all day      dentist\n")
        # DTSTAMP is the time of the run, so only the fixed lines are compared.
        calendar = run(["export"])
        need(calendar.startswith(b"BEGIN:VCALENDAR\r\n") and calendar.endswith(b"END:VCALENDAR\r\n") and
             all(line in calendar for line in (b"\r\nDTSTART;VALUE=DATE:20261112\r\n", b"\r\nSUMMARY:dentist\r\n")),
             f"export differs: {calendar!r}")
        print(f"PASS cal-archive-export {host}")
        run(["rm", "1"], b"removed line 1: 2026-11-12 dentist\n")
        run(["todo", "add", "take", "notes"], b"added line 1: [ ] take notes\n")
        run(["todo", "done", "1"], b"done line 1: [x] take notes\n")
        run(["todo", "undo", "1"], b"undo line 1: [ ] take notes\n")
        need((work / "store/events").read_bytes() == b"" and (work / "store/todos").read_bytes() == b"[ ] take notes\n", "stored bytes differ")
        print(f"PASS cal-archive-version-grid-store {host}")
        pty = subprocess.run([sys.executable, "-I", fixtures / "screen.py", exe], cwd=work, env=env,
                             capture_output=True, timeout=150)
        need((pty.returncode, pty.stdout, pty.stderr) == (0, (fixtures / "screen.out").read_bytes(), b""),
             f"packed PTY failed: {pty.stdout!r} {pty.stderr!r}")
        cases = len((fixtures / "screen.out").read_bytes().splitlines())
        print(f"PASS cal-archive-pty {host} cases={cases} sha256={hashlib.sha256(archive.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
