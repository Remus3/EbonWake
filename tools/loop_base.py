"""EW loop constants, small helpers and item records (plan 107 split of
tools/ew_loop.py, which re-exports every name here). Stdlib only."""

import contextlib
import datetime as _dt
import json
import os
import re
import subprocess
import time
from pathlib import Path

import eta
import ew_lane


INBOX_REL = "moon_sync_inbox"
OUTBOX_REL = "moon_sync_outbox"

CODE = "EW"
CONTROL_REL = Path("ops/loop/control")
HALT_REL = CONTROL_REL / "HALT"
LOCK_REL = CONTROL_REL / "loop.lock"
ROADMAP_REL = Path("docs/plans/ROADMAP.md")
BACKOFF_REL = CONTROL_REL / "backoff.json"
ITEMS_REL = CONTROL_REL / "loop_items"
WATCH_REL = CONTROL_REL / "loop_inbox_watch.json"
ORDERS_REL = CONTROL_REL / "loop_orders.json"
LEGACY_LEDGER_REL = CONTROL_REL / "inbox_ledger.jsonl"  # pre-kit-v8 shim (deviation 13)
DELIVERY_REL = CONTROL_REL / "delivery.jsonl"  # plan 093: one line per destination copy
# plan 098: review / fix / merge and push run in detached workers; merges into
# main serialize on MERGE_LOCK_REL; one push worker at a time (PUSH_WORKER_REL)
MERGE_LOCK_REL = CONTROL_REL / "merge.lock"
PUSH_WORKER_REL = CONTROL_REL / "push_worker.json"
PUSH_LAST_REL = CONTROL_REL / "push_last.json"
REVIEW_START_S = 300  # a launched worker that wrote no pid by then never started
TICK_TARGET_S = 60
REVIEW_LOG_KEEP = 10
NOTE_STAMP = "%Y-%m-%d-%H%M"  # the fleet's dashed note stamp (kit batch_note)
# Plan 096 (perf 2.1): one authoritative gate run per tree state. Verdicts are
# cached by the git tree of the gated working tree; a red one only for
# RED_TTL_S (a flake clears), an infrastructure red (suite-gate refusal or slot
# timeout, subprocess timeout / OSError, no ci workflow) never.
GATE_CACHE_REL = CONTROL_REL / "gate_verdicts.json"
GATE_CACHE_MAX = 200
RED_TTL_S = 2 * 3600
INFRA_RX = re.compile(r"SUITE-GATE:|TimeoutExpired|OSError|SubprocessError|fail closed|"
                      r"^infra-failed:")
# Responder diet (operator 2026-10-05) + kit v8 item 14: an ORDER / FIX /
# RULING note escalates to a lane work item (a lane does the work, the loop
# answers after merge); any other note is classified for free and only what
# classify() cannot settle gets one sonnet low-effort bare triage spawn. At
# most loop.max_notes_per_day (kit OUTBOUND_CAP 12 since v20.1; config may lower it, never
# raise it) outbound notes per local day.
DEFAULT_MAX_NOTES = 12
PROGRESS_TASK = "loop"
TICK_S = 900
HEADROOM = 3
BACKOFF_BASE_S = 1800
BACKOFF_CAP_S = 6 * 3600
MAX_ROUNDS = 3
MAX_ATTEMPTS = 2
DEFAULT_MAX_PLANS = 2
LANE_TIMEOUT_S = 5400
GATE_TIMEOUT_S = 1800
# Plan 099 (perf 2.5): model / effort per run kind. Opus only for implementation
# (plan, order, hand-off); sonnet for data refreshes, resolve-merge, research and
# fix rounds; effort low for the verifier and the order-closing inbox answer.
# Effort always goes through the kit's pick_effort (validated, explicit wins).
# load_config()["routes"] is this table plus valid loop.routes overrides.
ROUTES = {
    "plan": ("opus", "medium"),
    "order": ("opus", "medium"),
    "handoff": ("opus", "medium"),
    "data": ("sonnet", "medium"),
    "resolve": ("sonnet", "medium"),
    "deep-dive": ("sonnet", "medium"),
    "fix": ("sonnet", "medium"),
    "verify": ("sonnet", "low"),
    "inbox": ("sonnet", "low"),
}
ROUTE_EFFORTS = ("low", "medium", "high", "xhigh", "max")  # the kit's EFFORTS
_ROUTE_MODEL = re.compile(r"^(?:opus|sonnet|haiku|claude-[a-z0-9][a-z0-9.-]*)(?:\[1m\])?$")
_DATA_ID = re.compile(r"^D[0-9a-f]{6}$")  # plan 085 data_items id
NOTE_HEAD = 600
NOTE_MAX = 20000
DONE_STATES = ("merged", "no-change", "failed")
# lane-dirty: the kit refused the claim on a dirty lane worktree; it waits
# until that worktree is clean and unheld, then retries (recover_lane_dirty);
# gave-up: MAX_ATTEMPTS refused / lost dispatches, error kept.
ATTENTION_STATES = ("merge-conflict", "merge-refused", "failed-dirty", "lane-dirty",
                    "gave-up")
# an item in these states holds its unmerged work in rec["worktree"]
HOLD_STATES = ("ran", "committed")
IN_FLIGHT = ("dispatched",) + HOLD_STATES
# MAIN ORDER N3cf894 item 3: a loop item that ended here and that no session
# has read (no "read" stamp, `ew_loop.py read`) is counted in the status text
DEAD_STATES = ("gave-up", "failed")
# plan 058: a conflicting lane commit is kept under this ref in the main
# checkout (a re-claimed lane worktree can never orphan it) until it merges
KEEP_REF = "refs/ew/keep/"
# a kept record in these states still waits on its commit reaching main
RESOLVABLE = ("merge-conflict", "merge-refused", "refused", "lost", "paused", "no-change")
# one conflict line `<<<<<<< x` / `>>>>>>> x` left in a resolved file
MARKER_RX = re.compile(r"^(<{7}|>{7})(\s|$)", re.M)
DIRTY_WT_RX = re.compile(r"lane worktree (.+?) is dirty")
LIMIT_RX = re.compile(r"usage limit|rate[ -]?limit|\b429\b|limit reached|overloaded", re.I)
# MAIN ORDER N3cf894 item 1: a request throttle ("temporarily limiting
# requests") is not a failed attempt: the item goes back to pending (paused)
# and dispatches once backoff.json's until has passed.
THROTTLE_RX = re.compile(r"temporarily limiting requests", re.I)
VERDICT_RX = re.compile(r"^\s*VERDICT:\s*(PASS|FAIL)\b", re.I | re.M)
ROW_RX = re.compile(r"^\|\s*(\d{3})\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$")
# plan 019: a plan doc's first `Depends on:` line names the plans it builds on
DEPENDS_RX = re.compile(r"^Depends on:\s*(.+)$", re.M)
DEP_ID_RX = re.compile(r"(?<![0-9A-Za-z])\d{3}(?![0-9A-Za-z])")
NEED_RX = re.compile(r"^\d{3}$")
# FLEET item 1: physical acts, passwords and OAuth grants wait for the operator;
# per-host values (gitignored config/local.json) are set on the host, not by a lane.
SKIP_TAGS = (("operator", re.compile(r"^(OPERATOR\b|.*\(physical\))|\bphysical\b|"
                                     r"\bpasswords?\b|\boauth\b|\bper-host\b", re.I)),
             ("other-tree", re.compile(r"^MAIN\b")),
             ("info", re.compile(r"^(NOTE|INFO)\s*[:(]", re.I)))
STOP = {"the", "and", "for", "from", "with", "per", "via", "tab", "new", "plan", "into",
        "by", "of", "a", "an", "to", "in", "on", "vs"}
# Plan 096: no pytest - the loop's cached gate run on the same tree is the
# authoritative whole suite; the verifier reviews, it does not re-gate.
VERIFY_EXTRA = ("--allowedTools",
                "Bash(git diff:*),Bash(git status:*),"
                "Bash(npm test:*),Bash(node --test:*),Bash(python tools/leak_sweep.py:*)")
DEEP_EXTRA = ("--permission-mode", "acceptEdits", "--allowedTools",
              ew_lane.GATE_TOOLS + ",WebFetch,WebSearch")  # plan 163: no npm / gh
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)
_BREAKAWAY = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)


# ---------------------------------------------------------------- small helpers

def ascii_text(text, limit=None):
    table = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-",
             0x2014: "-", 0x2026: "...", 0xA0: " ", 0x0D: ""}
    s = str(text).translate(table)
    s = s.encode("ascii", "replace").decode("ascii")
    return s[:limit] if limit else s


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(ascii_text(text).encode("ascii"))
    tmp.replace(path)


HOP_RX = re.compile(r"^\s*HOP:\s*\d+\s*$")


def with_hop(body, n):
    """`HOP: n` under the title line (FLEET item 14 d), replacing any HOP line."""
    lines = [ln for ln in (body or "").splitlines() if not HOP_RX.match(ln)]
    at = 1 if lines and lines[0].lstrip().startswith("#") else 0
    lines.insert(at, f"HOP: {n}")
    return "\n".join(lines).rstrip("\n") + "\n"


def read_jsonl(path):
    """Dict lines of a JSON-lines file; [] when absent; bad lines skipped."""
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        with contextlib.suppress(ValueError):
            doc = json.loads(line)
            if isinstance(doc, dict):
                out.append(doc)
    return out


def read_json(path, default=None):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return doc


def iso(epoch):
    return _dt.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def _norm_path(p):
    return os.path.normcase(os.path.abspath(str(p)))


def epoch_of(text):
    """Epoch seconds of an ISO timestamp (a naive one is local time), or None."""
    try:
        return _dt.datetime.fromisoformat(str(text)).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):  # plan 149 TOOLS-06: out of range
        return None


def eta_label(seconds):
    return eta.fmt(seconds)[1:-1]  # "[~45m]" -> "~45m"


def _cfg_int(loop, key, default, minimum=0):
    """Plan 149 TOOLS-02: an int config value at or above minimum, else the
    default, so a typo in config/local.json never stops every tick."""
    v = loop.get(key, default)
    if isinstance(v, bool):
        return default
    try:
        v = int(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return v if v >= minimum else default


def load_config(root):
    doc = read_json(Path(root) / "config" / "local.json", {})
    doc = doc if isinstance(doc, dict) else {}
    loop = doc.get("loop") if isinstance(doc.get("loop"), dict) else {}
    # Fleet convention: MAIN byte-copies notes into <root>/moon_sync_inbox
    # (gitignored); replies go to <root>/moon_sync_outbox. Config overrides.
    def path_or(key, rel):
        v = loop.get(key)
        return v if isinstance(v, str) and v else str(Path(root) / rel)

    return {"inbox_dir": path_or("inbox_dir", INBOX_REL),
            "outbox_dir": path_or("outbox_dir", OUTBOX_REL),
            # plan 093: where a reply to <CODE> is copied (per-host, gitignored)
            "dest_inboxes": {str(k).upper(): str(v) for k, v in
                             (loop.get("dest_inboxes") or {}).items()
                             if v} if isinstance(loop.get("dest_inboxes"), dict) else {},
            "roster": loop.get("roster") if isinstance(loop.get("roster"), str) else None,
            "max_new_plans_per_day": _cfg_int(loop, "max_new_plans_per_day",
                                              DEFAULT_MAX_PLANS),
            "max_notes_per_day": min(_cfg_int(loop, "max_notes_per_day", DEFAULT_MAX_NOTES),
                                     DEFAULT_MAX_NOTES),
            "lane_timeout_s": _cfg_int(loop, "lane_timeout_s", LANE_TIMEOUT_S, minimum=1),
            "tick_s": _cfg_int(loop, "tick_s", TICK_S, minimum=1),
            "routes": load_routes(loop.get("routes"))}


def load_routes(over):
    """Plan 099: ROUTES with each valid per-kind override merged in. An unknown
    kind, a model that is not an alias / claude-* id, or an effort outside the
    kit's EFFORTS is ignored, so a config typo never stops a lane."""
    routes = dict(ROUTES)
    for kind, val in (over.items() if isinstance(over, dict) else ()):
        if kind not in routes or not isinstance(val, dict):
            continue
        model, effort = routes[kind]
        m, e = val.get("model", model), val.get("effort", effort)
        if isinstance(m, str) and _ROUTE_MODEL.match(m) and e in ROUTE_EFFORTS:
            routes[kind] = (m, e)
    return routes


def route_kind(rec):
    """Plan 099: the ROUTES key for a lane item. A resolve run is `resolve`
    whatever its base kind; a plan 085 data hand-off item is `data`; an
    unknown kind routes as a plan."""
    kind = rec.get("kind")
    if kind == "handoff" and _DATA_ID.match(str(rec.get("id", ""))):
        return "data"
    return kind if kind in ROUTES else "plan"


def route_kw(routes, kind, note, pick_effort):
    """{"model", "effort"} for one run: the route's model, its effort passed
    through the kit's pick_effort (validates it; an explicit effort wins)."""
    model, effort = routes.get(kind) or routes["plan"]
    return {"model": model, "effort": pick_effort(note, effort)}


# W48 EW-7: a small build runs on sonnet at medium. "Small" = the plan doc /
# order note / hand-off text names fewer than SIZE_FILES_MAX files and no new
# module; opus stays for a new module, a retry (refuted or failed attempt), a
# big plan, or a text that cannot be sized (none on record).
SIZE_FILES_MAX = 10
SIZE_KINDS = ("plan", "order", "handoff")
SMALL_ROUTE = ("sonnet", "medium")
_SIZE_FILE_RX = re.compile(
    r"(?<![\w./-])((?:[\w.-]+/)*[\w-]+\.(?:py|js|mjs|cjs|ts|json|md|html|css|txt|ps1|"
    r"ya?ml|toml))\b")
_NEW_MODULE_RX = re.compile(r"\bnew (?:module|file|tool|script|package)\b", re.I)
_CODE_FILE = re.compile(r"^(?:tools|server|app|tests)/.+\.(?:py|js|mjs|cjs|ts)$")


def size_route(route, kind, text, retry, exists=None):
    """(route, why) for one lane build. `route` = {"model", "effort"} from
    route_kw; `exists(path)` -> bool for a repo path (a named code file that
    does not exist yet is a new module); `retry` = a refuted / repeated run."""
    if kind not in SIZE_KINDS or route.get("model") != "opus":
        return route, f"kind {kind}"
    if retry:
        return route, "retry keeps opus"
    text = text or ""
    if not text.strip():
        return route, "unsized keeps opus"
    files = sorted(set(_SIZE_FILE_RX.findall(text)))
    new = _NEW_MODULE_RX.search(text)
    if not new and exists is not None:
        new = next((f for f in files if _CODE_FILE.match(f) and not exists(f)), None)
    if new:
        label = new if isinstance(new, str) else new.group(0)
        return route, f"new module ({label}) keeps opus"
    if len(files) >= SIZE_FILES_MAX:
        return route, f"{len(files)} files keeps opus"
    return ({"model": SMALL_ROUTE[0], "effort": SMALL_ROUTE[1]},
            f"{len(files)} files, no new module")


def is_limit(text):
    return bool(text) and bool(LIMIT_RX.search(str(text)) or is_throttle(text))


def is_throttle(text):
    return bool(text) and bool(THROTTLE_RX.search(str(text)))


def _ended_at(rec):
    for key in ("finished", "dispatched", "updated"):
        t = epoch_of(rec.get(key)) if rec.get(key) else None
        if t is not None:
            return t
    return None


def dead_items(recs, now):
    """Order N3cf894 item 3: (count, oldest age in whole days) of the loop
    items in DEAD_STATES that no session has read. Age runs from the item's
    finished, else dispatched, else updated stamp; never negative."""
    dead = [r for r in recs.values() if r.get("state") in DEAD_STATES and not r.get("read")]
    ages = [max(now - t, 0) for t in (_ended_at(r) for r in dead) if t is not None]
    return len(dead), int(max(ages) // 86400) if ages else 0


def dead_items_text(n, days):
    return f"dead items: {n}, oldest {days} days"


def mark_read(root, iid=None, clock=time.time):
    """A session has read a dead item (or every one, iid None): stamp "read"
    so the status text stops counting it. Returns the ids stamped; a second
    call stamps nothing (idempotent)."""
    items = Items(root)
    out = []
    for rec in items.all().values():
        if (iid is None or rec["id"] == iid) and rec.get("state") in DEAD_STATES \
                and not rec.get("read"):
            rec["read"] = iso(clock())
            items.put(rec)
            out.append(rec["id"])
    return out


def next_number(root, rel, pattern, width):
    nums = [int(p.name[:width]) for p in (Path(root) / rel).glob(pattern)
            if p.name[:width].isdigit()]
    return (max(nums) + 1) if nums else 1


# ---------------------------------------------------------------- item records

class Items:
    """One JSON file per work item under ops/loop/control/loop_items/."""

    def __init__(self, root):
        self.dir = Path(root) / ITEMS_REL

    def get(self, iid):
        return read_json(self.dir / f"{iid}.json")

    def put(self, rec):
        rec["updated"] = iso(time.time())
        atomic_write(self.dir / f"{rec['id']}.json", json.dumps(rec, indent=1, sort_keys=True))
        return rec

    def all(self):
        out = {}
        for p in sorted(self.dir.glob("*.json")):
            rec = read_json(p)
            if isinstance(rec, dict) and rec.get("id"):
                out[rec["id"]] = rec
        return out


# ---------------------------------------------------------------- backoff
# (order N3cf894 moved these out of the loop tick module to keep it under its
# size cap; re-exported there, the same objects)

def backoff_until(root):
    doc = read_json(Path(root) / BACKOFF_REL, {}) or {}
    return float(doc.get("until", 0) or 0)


def backoff_hit(root, now, reason):
    doc = read_json(Path(root) / BACKOFF_REL, {}) or {}
    prev = int(doc.get("delay_s", 0) or 0)
    delay = min(prev * 2, BACKOFF_CAP_S) if prev else BACKOFF_BASE_S
    doc = {"delay_s": delay, "until": now + delay, "reason": ascii_text(reason, 200),
           "since": iso(now)}
    atomic_write(Path(root) / BACKOFF_REL, json.dumps(doc))
    return doc


def backoff_clear(root):
    p = Path(root) / BACKOFF_REL
    if p.exists() and (read_json(p, {}) or {}).get("delay_s"):
        atomic_write(p, json.dumps({"delay_s": 0, "until": 0}))


def spawn_block(root, budget, now):
    """Why spawning must stop now (item f), or None. Shared by the tick and the
    detached lane worker, which re-checks after dispatch."""
    if (Path(root) / HALT_REL).exists():
        return "halted"
    if backoff_until(root) > now:
        return "backoff"
    if not budget.readable():
        return "budget unreadable"
    if budget.used() >= budget.cap - HEADROOM:
        return "runs cap"
    return None


# ---------------------------------------------------------------- plan 137 stalls

STALL_FLOOR_S = 600  # a progress file is never stalled under 10 min of silence


def stall_of(doc, now, floor_s=STALL_FLOOR_S):
    """Seconds a running lane's progress doc has been silent when that exceeds
    max(2 x its eta_s, floor_s) (FLEET item 12), else None. A finished,
    failed or blocked doc never stalls; a missing doc or `updated` is unknown,
    and unknown is not stalled."""
    if not isinstance(doc, dict) or doc.get("status") != "running":
        return None
    updated = epoch_of(doc.get("updated"))
    if updated is None:
        return None
    try:
        eta_s = float(doc.get("eta_s") or 0)
    except (TypeError, ValueError):
        eta_s = 0.0
    silent = now - updated
    return int(silent) if silent > max(2 * eta_s, floor_s) else None


def _fire_of(doc):
    """A loop.json doc's fire count; 0 for a malformed doc or value (plan 149
    TOOLS-08: a bad loop.json never stops the tick write or the checklist)."""
    v = doc.get("fire") if isinstance(doc, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return 0
    try:
        return max(int(v), 0)
    except (ValueError, OverflowError):
        return 0


def fire_count(prev):
    """This tick's fire number: the previous loop.json's plus one."""
    return _fire_of(prev) + 1


def handoff_session(text):
    """The `SESSION: <n>` counter of a hand-off file (CLAUDE.md loop rule 5), or None."""
    m = re.search(r"^SESSION:\s*(\d+)\s*$", text or "", re.M)
    return int(m.group(1)) if m else None


# Order N3cf894 item 2: a pytest summary line of one failing test
FAILED_TEST_RX = re.compile(r"^(?:FAILED|ERROR) (\S+)(?: - (.*))?$", re.M)


def timeout_only(detail):
    """(failed gate command, [test ids]) when a red gate's output holds only
    TimeoutError failures (every FAILED / ERROR summary line names it), else
    (None, []). The command is the detail's first line minus ` rc=N`."""
    head, _, body = (detail or "").partition("\n")
    m = re.match(r"^(.*) rc=-?\d+$", head)
    if not m or "pytest" not in m.group(1):
        return None, []
    hits = FAILED_TEST_RX.findall(body)
    if not hits or not all("TimeoutError" in (why or "") for _, why in hits):
        return None, []
    return m.group(1), list(dict.fromkeys(tid for tid, _ in hits))
