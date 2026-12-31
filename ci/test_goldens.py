#!/usr/bin/env python3
"""Check split-stream expectations against the committed combined transcripts."""
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WARNING = b"cal: golden/store/events:12: kept, not read: invalid date\n"
LISTING = b"Sun 2027-03-07\n"
BAD_DATE = b'cal list: "2026-11-31" is not a date (YYYY-MM-DD, today or tomorrow)\n'


def main():
    ns = runpy.run_path(str(ROOT / "ci/check.py"))
    goldens = ns["goldens"]
    refused = ns["Refused"]
    with tempfile.TemporaryDirectory(prefix="cal-golden-test-") as tmp:
        work = Path(tmp)
        source = work / "source"
        suite = source / "golden"
        suite.mkdir(parents=True)
        (suite / "list-birthday.args").write_text("list 2027-03-07\n")
        (suite / "list-birthday.out").write_bytes(WARNING + LISTING)
        (suite / "list-birthday.env").write_text("CAL_DIR=golden/store\n")
        (suite / "list-not-a-date.args").write_text("list 2026-11-31\n")
        (suite / "list-not-a-date.out").write_bytes(BAD_DATE)
        (suite / "writes.out").write_bytes(b"")
        (suite / "export.out").write_bytes(b"")
        if "screen" in ns:
            (suite / "screen.out").write_bytes(b"")
        wrong_stream = False

        def fake_run(argv, cwd, env, timeout):
            if cwd != source:
                raise SystemExit("FAIL cal-golden-streams: golden must run from the disposable source checkout")
            if argv[-1] == "2026-11-31":
                return SimpleNamespace(returncode=2, stdout=b"", stderr=BAD_DATE)
            if env.get("CAL_DIR") != "golden/store":
                raise SystemExit("FAIL cal-golden-streams: expected the fixture-relative CAL_DIR")
            if wrong_stream:
                return SimpleNamespace(returncode=0, stdout=WARNING + LISTING, stderr=b"")
            return SimpleNamespace(returncode=0, stdout=LISTING, stderr=WARNING)

        with patch.dict(goldens.__globals__, run=fake_run):
            goldens(work / "cal", source, work, {}, "fixture")
            wrong_stream = True
            try:
                goldens(work / "cal", source, work, {}, "fixture")
            except refused as error:
                if not str(error).startswith("list-birthday.args stdout:"):
                    raise
            else:
                raise SystemExit("FAIL cal-golden-streams: moving a warning to stdout passed")
    print("PASS cal-golden-streams relative fixture, diagnostics, and exit status")


if __name__ == "__main__":
    main()
