#!/usr/bin/env python3
"""Prove Cal's terminal behavior in a private foreground pseudoterminal."""
import argparse
from contextlib import contextmanager, suppress
import fcntl
import os
from pathlib import Path
import pty
import resource
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time

ENTER = b"\x1b[?1049h\x1b[?25l\x1b[2J"
LEAVE = b"\x1b[0m\x1b[?25h\x1b[?1049l"
MONTH = b"November 2026"
BAR = "←→↑↓ hjkl move".encode()
STORE = Path(__file__).resolve().parent / "store"
TIMEOUT = 8
TRANSCRIPT_BOUND = 1024 * 1024


class NoWitness(Exception):
    pass


def need(ok, reason):
    if not ok:
        raise NoWitness(reason)


def geometry(fd, rows, columns=80):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


def attributes(fd):
    state = termios.tcgetattr(fd)
    # Some kernels mark input for reprocessing when canonical mode returns.
    # This is transient queue state, not an application terminal setting.
    state[3] &= ~getattr(termios, "PENDIN", 0)
    return state


def screen_text(data, rows, columns):
    """What a terminal would show after `data`, as lines: cursor moves, erase to
    end of line, clear, the alternate screen and UTF-8 text; attributes dropped."""
    grid = [[" "] * columns for _ in range(rows)]
    r = c = i = 0
    text = data.decode("utf-8", "replace")
    while i < len(text):
        ch = text[i]
        if text.startswith("\x1b[", i):
            j = i + 2
            while j < len(text) and not "@" <= text[j] <= "~":
                j += 1
            params, final = text[i + 2:j], text[j:j + 1]
            if final == "H":
                parts = (params.split(";") + ["1", "1"])[:2]
                r = max(0, min(rows - 1, int(parts[0] or 1) - 1))
                c = max(0, min(columns - 1, int(parts[1] or 1) - 1))
            elif final == "K":
                grid[r][c:] = [" "] * len(grid[r][c:])
            elif final == "J" or (final in ("h", "l") and params == "?1049"):
                grid = [[" "] * columns for _ in range(rows)]
            i = j + 1
            continue
        if ch == "\r":
            c = 0
        elif ch == "\n":
            r = min(rows - 1, r + 1)
        elif ch >= " ":
            if c < columns:
                grid[r][c] = ch
            c += 1
        i += 1
    return ["".join(row).rstrip() for row in grid]


class Terminal:
    def __init__(self, cal, argv, env, cwd, size=(24, 80)):
        self.master, self.slave = pty.openpty()
        self.pid = None
        self.status = None
        self.report = bytearray()
        self.log = bytearray()
        self.channel, guard = socket.socketpair()
        try:
            geometry(self.slave, *size)
            self.pid = os.fork()
            if self.pid == 0:
                self.channel.close()
                self.supervise(cal, argv, env, cwd, guard)
            self.channel.settimeout(TIMEOUT)
            need(self.channel.recv(1) == b"R", "could not establish a foreground terminal")
            self.initial = attributes(self.slave)
            self.channel.sendall(b"G")
            self.channel.settimeout(None)
            os.set_blocking(self.master, False)
        except BaseException:
            self.close()
            raise
        finally:
            guard.close()

    def supervise(self, cal, argv, env, cwd, channel):
        # Keep the controlling session alive until the parent has inspected
        # termios. On macOS, exit of the session leader revokes the slave.
        child = None
        reaped = False
        code = 126
        try:
            os.close(self.master)
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            os.setsid()
            fcntl.ioctl(self.slave, termios.TIOCSCTTY, 0)
            os.tcsetpgrp(self.slave, os.getpgrp())
            # A typed Ctrl-C may signal the foreground group when ISIG is set.
            # Only the application should act on it; keep its supervisor alive.
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            channel.sendall(b"R")
            if channel.recv(1) != b"G":
                return
            child = os.fork()
            if child == 0:
                channel.close()
                self.child(cal, argv, env, cwd)
            while True:
                found, status = os.waitpid(child, os.WNOHANG)
                if found:
                    reaped = True
                    code = os.waitstatus_to_exitcode(status)
                    break
                if select.select([channel], [], [], 0.05)[0] and not channel.recv(1):
                    break
            if reaped:
                channel.sendall(f"{code}\n".encode())
                channel.recv(1)
        except BaseException as error:
            with suppress(OSError):
                os.write(2, f"screen harness supervisor: {error}\n".encode())
                channel.sendall(b"126\n")
        finally:
            if child and not reaped:
                # The unreaped direct child still owns this PID. Never use a group.
                with suppress(ProcessLookupError):
                    os.kill(child, signal.SIGKILL)
                os.waitpid(child, 0)
            os._exit(0)

    def child(self, cal, argv, env, cwd):
        try:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            for fd in (0, 1, 2):
                os.dup2(self.slave, fd)
            if self.slave > 2:
                os.close(self.slave)
            os.chdir(cwd)
            os.execve(cal, [str(cal), *argv], env)
        except BaseException as error:
            with suppress(OSError):
                os.write(2, f"screen harness child: {error}\n".encode())
            os._exit(126)

    def close(self):
        self.channel.close()
        if self.pid:
            os.waitpid(self.pid, 0)
        os.close(self.master)
        os.close(self.slave)

    def poll(self):
        if self.status is None and select.select([self.channel], [], [], 0)[0]:
            data = self.channel.recv(32)
            need(bool(data), "PTY supervisor exited without reporting the child")
            self.report.extend(data)
            if self.report.endswith(b"\n"):
                self.status = int(self.report)
        return self.status

    def read(self, timeout):
        if not select.select([self.master], [], [], timeout)[0]:
            return False
        try:
            data = os.read(self.master, 16384)
        except BlockingIOError:
            return False
        self.log.extend(data)
        need(len(self.log) <= TRANSCRIPT_BOUND, "terminal transcript exceeded the test budget")
        return bool(data)

    def expect(self, text, after=0):
        deadline = time.monotonic() + TIMEOUT
        while self.log.find(text, after) < 0:
            remaining = deadline - time.monotonic()
            need(remaining > 0, f"terminal never showed {text!r}")
            more = self.read(min(remaining, 0.1))
            if not more:
                need(self.poll() is None, f"terminal exited {self.status} before showing {text!r}")

    def screen(self):
        rows, columns = struct.unpack("HHHH", fcntl.ioctl(self.slave, termios.TIOCGWINSZ, bytes(8)))[:2]
        return screen_text(bytes(self.log), rows, columns)

    def shows(self, text):
        deadline = time.monotonic() + TIMEOUT
        while not any(text in line for line in self.screen()):
            remaining = deadline - time.monotonic()
            need(remaining > 0, f"screen never showed {text!r}")
            if not self.read(min(remaining, 0.1)):
                need(self.poll() is None, f"terminal exited {self.status} before showing {text!r}")

    def gone(self, text):
        deadline = time.monotonic() + TIMEOUT
        while any(text in line for line in self.screen()):
            remaining = deadline - time.monotonic()
            need(remaining > 0, f"screen still shows {text!r}")
            if not self.read(min(remaining, 0.1)):
                need(self.poll() is None, f"terminal exited {self.status} while showing {text!r}")

    def send(self, data):
        need(os.write(self.master, data) == len(data), "partial write to the test terminal")

    def pause(self, seconds):
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            self.read(remaining)
        need(self.poll() is None, "the terminal quit on a lone Escape")

    def complete(self):
        deadline = time.monotonic() + TIMEOUT
        while self.poll() is None:
            remaining = deadline - time.monotonic()
            need(remaining > 0, "the terminal did not exit")
            self.read(min(remaining, 0.1))
        while self.read(0):
            pass
        return self.status

    def started(self):
        self.expect(ENTER)
        self.expect(MONTH)
        self.expect(BAR)
        need(attributes(self.slave)[3] & (termios.ICANON | termios.ECHO) == 0,
             "interactive mode did not disable canonical input and echo")

    def restored(self, exits=(0,)):
        code = self.complete()
        need(code in exits, f"terminal exit {code}, expected one of {exits}")
        need(LEAVE in self.log and self.log.index(LEAVE) > self.log.index(ENTER), "alternate screen or cursor was not restored")
        restored = attributes(self.slave)
        need(restored == self.initial, f"terminal attributes were not restored: before={self.initial!r} after={restored!r}")


@contextmanager
def terminal(cal, argv, cwd, env, size=(24, 80), **extra):
    session = Terminal(cal, argv, dict(env, **extra), cwd, size)
    try:
        yield session
    finally:
        session.close()


def witnesses(cal, cwd, env):
    fixed = ["-i", "-d", "2026-11-10"]
    with terminal(cal, ["--interactive", *fixed[1:]], cwd, env) as tty:
        tty.started()
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen long-option quit restored", flush=True)

    with terminal(cal, fixed, cwd, env) as tty:
        tty.started()
        tty.send(b"\x03")
        tty.restored()
    print("PASS cal-screen Ctrl-C byte restored", flush=True)

    with terminal(cal, fixed, cwd, env, CAL_DEBUG="trap") as tty:
        tty.started()
        tty.send(b"!")
        tty.restored((-signal.SIGABRT, 128 + signal.SIGABRT))
    print("PASS cal-screen own test trap restored", flush=True)

    with terminal(cal, fixed, cwd, env) as tty:
        tty.started()
        tty.send(b"\x1b[C]]j")
        tty.shows("January 2027")
        tty.send(b"{")
        tty.shows("January 2026")
        tty.send(b"t")
        tty.shows(MONTH.decode())
        tty.send(b"\x1b")
        tty.pause(0.15)
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen navigation today and lone Escape", flush=True)

    with terminal(cal, fixed, cwd, env) as tty:
        tty.started()
        after = len(tty.log)
        tty.send(b"l")
        # One move writes two cells: the 10th, left only underlined, and the 11th.
        tty.expect(b"\x1b[5;10H\x1b[4m 10 \x1b[0m\x1b[7m 11 \x1b[0m", after)
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen one move writes only two cells", flush=True)

    with terminal(cal, fixed, cwd, env) as tty:
        tty.started()
        tty.send(b"ll")
        after = len(tty.log)
        tty.send(b"\x0c")
        tty.expect(b"\x1b[2J", after)
        tty.send(b"l")
        tty.shows(MONTH.decode())
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen Ctrl-L draws the whole screen again", flush=True)

    with terminal(cal, fixed, cwd, env) as tty:
        tty.started()
        after = len(tty.log)
        geometry(tty.slave, 18)
        tty.expect(b"\x1b[18;1H\x1b[7m" + BAR, after)
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen resize redraws and restores", flush=True)

    with terminal(cal, fixed, cwd, env, TERM="dumb") as tty:
        need(tty.complete() == 1, "TERM=dumb did not refuse")
        need(b"cal -i: TERM is dumb, so the screen can't be drawn" in tty.log,
             "TERM=dumb did not explain the refusal")
        need(ENTER not in tty.log and LEAVE not in tty.log and attributes(tty.slave) == tty.initial,
             "TERM=dumb changed the terminal")
    print("PASS cal-screen TERM=dumb refused without changes", flush=True)

    with terminal(cal, fixed, cwd, env, CAL_DIR=str(STORE)) as tty:
        tty.started()
        tty.shows("Agenda")
        tty.shows("night class")
        tty.send(b"]")
        tty.shows("December 2026")
        tty.send(b"\x1b[5~")
        tty.shows("November 2026")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen panes show the store and page by months", flush=True)

    with terminal(cal, fixed, cwd, env, size=(40, 160), CAL_DIR=str(STORE)) as tty:
        tty.started()
        tty.shows("July 2027")
        tty.send(b"]]]]]]]]]")
        tty.shows("October 2027")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen wide window scrolls by a row of months", flush=True)

    with terminal(cal, fixed, cwd, env, CAL_DIR=str(STORE)) as tty:
        tty.started()
        tty.shows("Agenda")
        geometry(tty.slave, 14, 50)
        tty.send(b"l")
        tty.shows("cal needs a window of 52×15")
        geometry(tty.slave, 24, 80)
        tty.send(b"h")
        tty.shows("Agenda")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen too small a window says so and recovers", flush=True)

    why = b"cal -i: standard input and output must be a terminal\n"
    pipe = subprocess.run([cal, *fixed], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=TIMEOUT)
    need((pipe.returncode, pipe.stdout, pipe.stderr) == (1, b"", why), "nonterminal input/output did not refuse exactly")
    print("PASS cal-screen nonterminal refused with exit 1", flush=True)


def dialogs(cal, cwd, env):
    """The dialogs, writing to a copy of the test calendar made for them."""
    store = Path(cwd) / "screen.tmp"
    store.mkdir()
    for name in ("events", "todos"):
        shutil.copyfile(STORE / name, store / name)
    fixed = ["-i", "-d", "2026-11-10"]

    def run(**extra):
        return terminal(cal, fixed, cwd, env, CAL_DIR=str(store), **extra)

    def saved():
        return (store / "events").read_bytes(), (store / "todos").read_bytes()

    before = saved()
    with run() as tty:
        tty.started()
        tty.send(b"a")
        tty.shows("New event")
        tty.send(b"\x1b")
        tty.gone("New event")
        tty.send(b"q")
        tty.restored()
    need(saved() == before, "a cancelled dialog changed the store")
    print("PASS cal-screen dialog opens and cancels", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"adentist again\t\t\t14:00-15:00\r")
        tty.gone("New event")
        tty.shows("14:00-15:00 dentist again")
        tty.shows("added events line 21")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen event added with keys typed ahead", flush=True)

    before = saved()
    with run() as tty:
        tty.started()
        tty.send(b"a")
        tty.shows("New event")
        tty.send(b"x\t\t\t25:30\r")
        tty.shows("Time: 25:30 is not a time")
        tty.send(b"\x1b")
        tty.shows("Discard this event? (y/N)")
        tty.send(b"n")
        tty.gone("Discard")
        tty.send(b"\x1b")
        tty.shows("Discard")
        tty.send(b"y")
        tty.gone("New event")
        tty.send(b"q")
        tty.restored()
    need(saved() == before, "a refused and discarded event changed the store")
    print("PASS cal-screen wrong time refused and discard asked", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"n")
        tty.shows("New todo")
        tty.send(b"renew the car tax\ttomorrow\r")
        tty.gone("New todo")
        tty.shows("2026-11-11 renew the car")
        tty.shows("added todos line 6")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen todo added, due tomorrow", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"a")
        tty.shows("New event")
        tty.send(b"dentist")
        geometry(tty.slave, 40, 160)
        tty.shows("dentist")
        geometry(tty.slave, 14, 50)
        tty.shows("cal needs")
        geometry(tty.slave, 24, 80)
        tty.shows("New event")
        tty.send(b"\r")
        tty.gone("New event")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen resize with a dialog open", flush=True)

    before = saved()
    with run() as tty:
        tty.started()
        tty.send(b"a")
        tty.shows("New event")
        tty.send(b"abc")
        tty.send(b"\x03")
        tty.restored()
    print("PASS cal-screen Ctrl-C with a dialog open restored", flush=True)

    with run(CAL_DEBUG="trap") as tty:
        tty.started()
        tty.send(b"n")
        tty.shows("New todo")
        tty.send(b"!")
        tty.restored((-signal.SIGABRT, 128 + signal.SIGABRT))
    need(saved() == before, "a dialog left without saving changed the store")
    print("PASS cal-screen trap with a dialog open restored", flush=True)

    events, todos = (part.decode().split("\n") for part in saved())
    need(events[-4:] == ["2026-11-10 every week until 2026-11-01 class", "2026-11-10 14:00-15:00 dentist again",
                         "2026-11-10 dentist", ""], f"events added by the dialogs: {events[-4:]!r}")
    need(todos[-2:] == ["[ ] 2026-11-11 renew the car tax", ""], f"todo added by the dialog: {todos[-2:]!r}")
    print("PASS cal-screen the store holds exactly what was added", flush=True)


def focus_and_edits(cal, cwd, env):
    """The help, the focus and the colour, then editing, deleting and ticking
    from the agenda and the todos, in a fresh copy of the test calendar."""
    store = Path(cwd) / "screen.tmp"
    shutil.rmtree(store, ignore_errors=True)
    store.mkdir()
    for name in ("events", "todos"):
        shutil.copyfile(STORE / name, store / name)
    fixed = ["-i", "-d", "2026-11-10"]

    def run(size=(24, 80), **extra):
        return terminal(cal, fixed, cwd, env, size=size, CAL_DIR=str(store), **extra)

    with run() as tty:
        tty.started()
        tty.send(b"?")
        tty.shows("Help: any key closes it")
        tty.send(b"q")
        tty.gone("Help")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen help opens and q only closes it", flush=True)

    with run() as tty:
        tty.expect("\x1b[36m┌".encode())
        tty.expect(b"\x1b[2m")
        tty.send(b"\t")
        tty.shows("Enter edit")
        tty.send(b"\t")
        tty.shows("Space done")
        tty.send(b"\t")
        tty.shows("Enter agenda")
        tty.send(b"\r")
        tty.shows("Enter edit")
        tty.send(b"\x1b")
        tty.shows("Enter agenda")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen focus goes round the panes in colour", flush=True)

    with run(NO_COLOR="1") as tty:
        tty.started()
        tty.send(b"q")
        tty.restored()
    need(b"\x1b[36m" not in tty.log, "NO_COLOR did not stop the colour")
    print("PASS cal-screen NO_COLOR writes no colour", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"\r")
        tty.send(b"\r")
        tty.shows("Edit event")
        tty.send(b" meeting\r")
        tty.gone("Edit event")
        tty.shows("changed events line 2")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen event edited from the agenda", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"\rj")
        tty.send(b"x")
        tty.shows('Delete "dentist"? (y/N)')
        tty.send(b"n")
        tty.gone("Delete")
        tty.send(b"x")
        tty.shows("Delete")
        tty.send(b"y")
        tty.gone("Delete")
        tty.shows("deleted events line 3")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen event deleted after asking", flush=True)

    with run() as tty:
        tty.started()
        tty.send(b"\t\t")
        tty.send(b" ")
        tty.shows("todos line 1 done")
        tty.send(b" ")
        tty.shows("todos line 1 not done")
        tty.send(b"j\r")
        tty.shows("Edit todo")
        tty.send(b"\x1b")
        tty.gone("Edit todo")
        tty.send(b"jx")
        tty.shows("Delete")
        tty.send(b"y")
        tty.shows("deleted todos line 3")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen todos ticked, edited and deleted", flush=True)

    with run(size=(15, 52)) as tty:
        tty.expect(ENTER)
        tty.shows("Enter agenda  ? help  q quits")
        tty.send(b"q")
        tty.restored()
    print("PASS cal-screen narrow key bar keeps help and quit", flush=True)

    events = (store / "events").read_bytes().decode().split("\n")[:3]
    need(events == ["# ~/.cal/events: one event a line. Edit freely; cal keeps lines it can't read.",
                    "2026-11-10 09:00-09:30 standup meeting",
                    "2026-11-12 09:00 call the garage about the brakes and the winter tyres"],
         f"events after editing and deleting: {events!r}")
    todos = (store / "todos").read_bytes().decode()
    need(todos == "[ ] buy stamps\n[ ] 2026-11-15 renew passport\n[] no space in the box\n"
         "[ ] 2026-11-31 a due date that isn't one\n", f"todos after ticking and deleting: {todos!r}")
    print("PASS cal-screen the store holds exactly what the keys did", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cal", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="cal-screen-") as tmp:
            root = Path(tmp)
            env = dict(HOME=tmp, CAL_DIR=str(root / "no-store"), LC_ALL="C", TZ="UTC0", TERM="xterm-256color",
                       PATH=os.defpath, SHELL="/bin/sh")
            witnesses(args.cal.resolve(), root, env)
            dialogs(args.cal.resolve(), root, env)
            focus_and_edits(args.cal.resolve(), root, env)
    except (NoWitness, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL cal-screen: {error}")


if __name__ == "__main__":
    main()
