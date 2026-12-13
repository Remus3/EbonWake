"""W49-3: the loop tick's note of a down EW server, read from the server's own
ops/runtime/server-exit.log (server/ew/exitlog.py). No network probe: an EXIT line
as the last line = stopped (with its reason); a START line whose pid is gone =
died without an exit line. Stdlib only."""

import datetime as _dt
import importlib.util
import json
import re
import urllib.request
from pathlib import Path

LOG_REL = ("ops", "runtime", "server-exit.log")
_RX = re.compile(r"^(\S+) (START|EXIT) pid=(\d+)(?: by=\S+)?(?: start=\S+)?(?: reason=(.*))?$")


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


# -- W50-EW-1: the tick refreshes patch_flag.json daily, no dashboard visit needed

REFRESH_REL = ("ops", "runtime", "patch_flag_refresh.json")  # gitignored runtime state
SIGNALS_PATH = "/api/signals"  # a GET runs VerdictService.signal(), which writes the flag
_PORTS = Path(__file__).resolve().parent.parent / "server" / "ew" / "ports.py"


def _server_port():
    spec = importlib.util.spec_from_file_location("ew_ports_w50", _PORTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SERVER


def _fetch_signals():
    """GET the local server's /api/signals (read-only, loopback, short timeout)."""
    url = f"http://127.0.0.1:{_server_port()}{SIGNALS_PATH}"
    with urllib.request.urlopen(url, timeout=8) as r:  # noqa: S310 - fixed loopback URL
        return r.status


def refresh_patch_flag(main, now, fetch=None):
    """Once per local day, GET /api/signals so the server re-evaluates the newest
    patch and rewrites ops/runtime/patch_flag.json. Idempotent: the day is
    recorded only after a successful GET, so a down server is retried on the next
    tick and a finished day is a no-op. Returns a one-line note or None."""
    day = _dt.date.fromtimestamp(now).isoformat()
    path = Path(main).joinpath(*REFRESH_REL)
    try:
        if json.loads(path.read_text(encoding="ascii")).get("day") == day:
            return None
    except (OSError, ValueError, AttributeError):
        pass
    try:
        (fetch or _fetch_signals)()
    except Exception as exc:  # noqa: BLE001 - a down server never fails a tick
        return f"patch flag refresh deferred: {type(exc).__name__}"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"day": day}) + "\n", encoding="ascii", newline="\n")
    tmp.replace(path)
    return f"patch flag refreshed for {day}"
