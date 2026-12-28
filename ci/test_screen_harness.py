#!/usr/bin/env python3
"""The terminal harness must reject a bad exit even when it printed a calendar."""
from pathlib import Path
import os
import runpy
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "golden/screen.py"
FIXTURE = r'''
import os, sys, termios, tty
initial = termios.tcgetattr(0)
tty.setraw(0)
os.write(1, b"\x1b[?1049h\x1b[?25l\x1b[2JNovember 2026 arrows or hjkl move")
if os.read(0, 1) != b"q":
    sys.exit(5)
if sys.argv[1] != "no-mode-restore":
    termios.tcsetattr(0, termios.TCSANOW, initial)
if sys.argv[1] != "no-cursor-visible":
    os.write(1, b"\x1b[0m\x1b[?25h\x1b[?1049l")
'''


def main():
    if not HARNESS.is_file():
        raise SystemExit("FAIL cal-screen-harness: no checked-in PTY driver")
    scope = runpy.run_path(str(HARNESS))
    terminal, no_witness = scope["terminal"], scope["NoWitness"]
    checks = {"good": None,
              "no-mode-restore": "terminal attributes were not restored",
              "no-cursor-visible": "alternate screen or cursor was not restored"}
    with tempfile.TemporaryDirectory(prefix="cal-screen-fixture-") as tmp:
        fixture = Path(tmp) / "child.py"
        fixture.write_text(FIXTURE)
        for scenario, expected in checks.items():
            got = None
            try:
                with terminal(Path(sys.executable), [str(fixture), scenario], tmp,
                              dict(PATH=os.defpath, HOME=tmp, SHELL="/bin/sh")) as session:
                    session.started()
                    session.send(b"q")
                    session.restored()
            except no_witness as error:
                got = str(error)
            if got != expected:
                raise SystemExit(f"FAIL cal-screen-harness: {scenario} got {got!r}, wanted {expected!r}")
            print(f"PASS cal-screen-harness {scenario}", flush=True)


if __name__ == "__main__":
    main()
