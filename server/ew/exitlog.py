"""W49-3: why the EW server stopped.

`python -m server.ew` wraps its serve loop in `Run`: a START line when it begins and one
EXIT line when it ends, in ops/runtime/server-exit.log (gitignored runtime state):

    <iso ts> START pid=<n>
    <iso ts> EXIT pid=<n> start=<iso ts> reason=<clean | KeyboardInterrupt | signal NAME |
                                                  exception Type: msg | killed ...>

SIGTERM / SIGBREAK become a `Stopped` exception so the reason is recorded; a hard kill
(TerminateProcess) cannot be caught, so the next START closes the dangling one as
`killed (no exit line)`, and the loop tick reads a dangling START whose pid is gone the
same way (tools/loop_server.py). Stdlib only; a log failure never stops the server.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import os
import signal
from pathlib import Path

LOG_REL = ("ops", "runtime", "server-exit.log")
MAX_REASON = 160
MAX_LOG_BYTES = 64 * 1024


class Stopped(BaseException):
    """A stop signal arrived; carries the signal name."""


def _now():
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _ascii(text):
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in str(text))[:MAX_REASON]


def _append(path, line):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = path.read_text(encoding="ascii", errors="replace").splitlines()
    except OSError:
        lines = []
    lines.append(line)
    while len("\n".join(lines)) > MAX_LOG_BYTES and len(lines) > 2:
        lines.pop(0)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    os.replace(tmp, path)


def last_line(path):
    try:
        lines = Path(path).read_text(encoding="ascii", errors="replace").splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""


def reason_of(exc):
    """The recorded reason for the exception that ended the run (None = clean)."""
    if exc is None:
        return "clean"
    if isinstance(exc, Stopped):
        return f"signal {exc}"
    if isinstance(exc, KeyboardInterrupt):
        return "KeyboardInterrupt"
    if isinstance(exc, SystemExit):
        return f"SystemExit {exc.code}"
    return _ascii(f"exception {type(exc).__name__}: {exc}")


class Run:
    """Context manager: START on enter, one EXIT line on exit (exceptions propagate,
    except Stopped, which is a requested stop)."""

    def __init__(self, path, pid=None, now=_now, install_signals=True):
        self.path, self.pid, self.now = Path(path), pid or os.getpid(), now
        self.install_signals = install_signals
        self.reason = None  # a caller may set it (e.g. a swallowed KeyboardInterrupt)
        self.started = None
        self._old = {}

    def _log(self, line):
        with contextlib.suppress(OSError):
            _append(self.path, line)

    def _handler(self, signum, frame):
        raise Stopped(signal.Signals(signum).name)

    def __enter__(self):
        self.started = self.now()
        prev = last_line(self.path).split()
        if len(prev) >= 3 and prev[1] == "START":  # the last run left no EXIT line
            self._log(f"{self.started} EXIT {prev[2]} start={prev[0]} "
                      "reason=killed (no exit line, found at next start)")
        self._log(f"{self.started} START pid={self.pid}")
        if self.install_signals:
            for name in ("SIGTERM", "SIGBREAK"):
                sig = getattr(signal, name, None)
                with contextlib.suppress(ValueError, OSError):  # not the main thread
                    if sig is not None:
                        self._old[sig] = signal.signal(sig, self._handler)
        return self

    def __exit__(self, etype, exc, tb):
        for sig, old in self._old.items():
            with contextlib.suppress(ValueError, OSError, TypeError):
                signal.signal(sig, old)
        reason = reason_of(exc) if exc is not None or self.reason is None else self.reason
        self._log(f"{self.now()} EXIT pid={self.pid} start={self.started} reason={reason}")
        return isinstance(exc, Stopped)
