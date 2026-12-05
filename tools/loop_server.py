"""W49-3: the loop tick's note of a down EW server, read from the server's own
ops/runtime/server-exit.log (server/ew/exitlog.py). No network probe: an EXIT line
as the last line = stopped (with its reason); a START line whose pid is gone =
died without an exit line. Stdlib only."""

import re
from pathlib import Path

LOG_REL = ("ops", "runtime", "server-exit.log")
_RX = re.compile(r"^(\S+) (START|EXIT) pid=(\d+)(?: start=\S+)?(?: reason=(.*))?$")


def down_note(main, pid_alive):
    """One ASCII line when the log says the server is down, else None."""
    try:
        lines = Path(main).joinpath(*LOG_REL).read_text(
            encoding="ascii", errors="replace").splitlines()
    except OSError:
        return None
    m = _RX.match(lines[-1]) if lines else None
    if m is None:
        return None
    ts, kind, pid, reason = m.group(1), m.group(2), int(m.group(3)), m.group(4)
    if kind == "EXIT":
        return f"EW server down since {ts}: {reason or 'no reason'}"[:200]
    if not pid_alive(pid):
        return f"EW server down: pid {pid} (started {ts}) gone, no exit line"
    return None
