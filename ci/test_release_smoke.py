#!/usr/bin/env python3
"""The archived runtime check must keep fixture paths across a cwd change."""
from contextlib import chdir, redirect_stdout
import io
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
from unittest.mock import patch

CHECK = Path(__file__).resolve().with_name("release-smoke.py")
TOP = "cal-0.1.1-x86_64-unknown-linux-gnu"


def main():
    invoke = subprocess.run
    package = subprocess.check_output([sys.executable, "-I", str(CHECK.with_name("test_package.py")), "--version"], text=True, timeout=15).strip()
    assert TOP == f"cal-{package}-x86_64-unknown-linux-gnu", f"the fixture archive is not the package version {package}"
    with tempfile.TemporaryDirectory(prefix="cal-archive-path-test-") as work, chdir(work):
        fixtures = Path("rehearsal/smoke-work")
        fixtures.mkdir(parents=True)
        (fixtures / "feb-2026.out").write_bytes(b"test grid\n")
        (fixtures / "screen.py").write_text("from pathlib import Path\nimport sys\nassert not Path('rehearsal').exists()\nassert Path(sys.argv[1]).is_file()\nprint('driver ran in the clean directory')\n")
        (fixtures / "screen.out").write_text("driver ran in the clean directory\n")
        archive = f"{TOP}.tar.gz"
        with tarfile.open(archive, "w:gz") as blob:
            info = tarfile.TarInfo(TOP)
            info.type = tarfile.DIRTYPE
            blob.addfile(info)
            for name in ("cal", "BUILD.json", "THIRD-PARTY-NOTICES", "LICENSE", "LICENSE-TRAINING-DATA", "README.md", "CHANGELOG.md", "wolf-toolchain.toml"):
                blob.addfile(tarfile.TarInfo(f"{TOP}/{name}"))
        rows = {
            "--version": b"cal 0.1.1\n", "-d": b"test grid\n",
            "add": b"added line 1: 2026-11-12 dentist\n",
            "list": b"Thu 2026-11-12\n    1  all day      dentist\n",
            "rm": b"removed line 1: 2026-11-12 dentist\n",
            "todo add": b"added line 1: [ ] take notes\n",
            "export": b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261112\r\nSUMMARY:dentist\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
            "todo done": b"done line 1: [x] take notes\n",
            "todo undo": b"undo line 1: [ ] take notes\n",
        }

        asked = []

        def run(argv, **kw):
            # Stub only the compiled Cal and platform linkage. The fixture
            # Python process and its change of cwd really run.
            if argv[0] == sys.executable:
                return invoke(argv, **kw)
            asked.append(argv[1])
            store = Path(kw["env"]["CAL_DIR"])
            store.mkdir(exist_ok=True)
            (store / "events").write_bytes(b"")
            (store / "todos").write_bytes(b"[ ] take notes\n")
            key = " ".join(argv[1:3]) if argv[1] == "todo" else argv[1]
            return subprocess.CompletedProcess(argv, 0, rows[key], b"")

        smoke = runpy.run_path(str(CHECK))["main"]
        evidence = io.StringIO()
        with patch.object(subprocess, "run", run), patch.object(subprocess, "check_output", return_value=b"X86-64 ld-linux-x86-64.so.2 [libc.so.6]"), patch.object(sys, "argv", [str(CHECK), archive, str(fixtures)]), redirect_stdout(evidence):
            smoke()
        assert "PASS cal-archive-pty x86_64-unknown-linux-gnu" in evidence.getvalue()
        assert "export" in asked, "the archived Cal was never asked to export"
        print("PASS cal-release-smoke relative fixtures survive a clean working directory")


if __name__ == "__main__":
    main()
