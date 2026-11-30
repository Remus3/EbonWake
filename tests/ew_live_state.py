"""zoneflake: the live files the scheduled loop tick (\\EbonwakeOps\\LaneLoop,
tools/ew_loop.py tick, every 15 min) owns and rewrites while a suite runs.

tests/conftest.py passes TICK_OWNED to fleet_test_guard.install(extra_ignore=)
- the kit-sanctioned route for "a tree whose tick rewrites OTHER watched
files" - so a tick firing mid-suite no longer fails the session guard. Paths
come from the loop's own constants so a renamed file cannot drift out of the
list. Anything not listed here (HALT and other declared stop sentinels, any
other control file, any outbox file that is not an EW note) stays watched.

Adjudicated 2026-11-29 (choice B): the tick's own reply notes
(moon_sync_outbox/*-from-EW-*) are ignored. Reverses if an EW note appears in
the live outbox during a suite with no matching tick record (a test wrote it):
then the tick defers notes while a suite runs, or ew_hermetic pins the
outbox to tmp."""

import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import ledger_rotate  # noqa: E402
import loop_base  # noqa: E402


def _rel(p):
    return Path(p).as_posix()


def _watch_lock(p):
    """zoneflake2: a kit fleet_watch.watch_lock is a DIRECTORY holding a pid
    file, built as .<name>.new.<hex>/ and renamed aside as .<name>.stale.<hex>/
    on a takeover, so the kit's "*.lock" glob never matches its files."""
    p = Path(p)
    return (_rel(p) + "/*", _rel(p.parent / f".{p.name}.") + "*")


TICK_OWNED = (
    _rel(loop_base.WATCH_REL),                         # every tick
    _rel(loop_base.ORDERS_REL),
    _rel(loop_base.BACKOFF_REL),
    _rel(loop_base.GATE_CACHE_REL),
    _rel(loop_base.PUSH_LAST_REL),
    _rel(loop_base.PUSH_WORKER_REL),
    _rel(loop_base.ITEMS_REL) + "/*",
    _rel(loop_base.CONTROL_REL / ledger_rotate.MARKER),
    _rel(loop_base.OUTBOX_REL) + "/*-from-" + loop_base.CODE + "-*",
    *_watch_lock(loop_base.LOCK_REL),                  # the tick itself
    *_watch_lock(loop_base.MERGE_LOCK_REL),            # review / merge / push workers
)
