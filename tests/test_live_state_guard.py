"""zoneflake: the kit live-state guard (FLEET-COMMON 16 d) failed the gated
suite whenever the 15-minute loop tick fired mid-run, because the tick rewrites
watched control files the kit IGNORE does not cover (loop_inbox_watch.json on
every tick; items, orders, gate cache, push and backoff state on some). The
session-scoped failure lands on the last test collected
(test_zoneinfo.py::test_route_zones_xp). The kit sanctions `extra_ignore` for
tick-owned files; the guard must still catch every other live write.
Adjudicated: the tick's own EW reply notes in the outbox are ignored too
(choice B); every other outbox file, HALT and the stop sentinels stay watched."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops" / "fleet_kit"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ew_live_state  # noqa: E402
import fleet_test_guard as g  # noqa: E402
import ledger_rotate  # noqa: E402
import loop_base  # noqa: E402

IGNORE = g.IGNORE + ew_live_state.TICK_OWNED

TICK_WRITES = [
    loop_base.WATCH_REL,
    loop_base.ORDERS_REL,
    loop_base.BACKOFF_REL,
    loop_base.GATE_CACHE_REL,
    loop_base.PUSH_LAST_REL,
    loop_base.PUSH_WORKER_REL,
    loop_base.ITEMS_REL / "171.json",
    loop_base.ITEMS_REL / "DD-20261113.json",
    loop_base.CONTROL_REL / ledger_rotate.MARKER,
    Path(loop_base.OUTBOX_REL) / "2026-11-29-2046-from-EW-ANSWER-re-x-ONE-ANSWER.md",
]


def _tree(tmp_path, rels):
    for rel in rels:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{}\n", encoding="ascii", newline="\n")
    (tmp_path / "ops" / "stop_sentinels.json").write_text(
        '{"paths": ["ops/loop/control/HALT"]}\n', encoding="ascii", newline="\n")
    return tmp_path


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"changed": true}\n', encoding="ascii", newline="\n")


@pytest.mark.parametrize("rel", TICK_WRITES, ids=lambda r: Path(r).as_posix())
def test_a_tick_rewrite_mid_suite_is_not_a_guard_failure(tmp_path, rel):
    root = _tree(tmp_path, TICK_WRITES)
    before = g.snapshot(root, g.WATCH, IGNORE)
    _touch(root / rel)
    assert g.verdict(*g.compare(before, g.snapshot(root, g.WATCH, IGNORE))) == ""


def test_a_tick_creating_or_dropping_an_item_is_not_a_failure(tmp_path):
    root = _tree(tmp_path, [loop_base.ITEMS_REL / "171.json"])
    before = g.snapshot(root, g.WATCH, IGNORE)
    _touch(root / loop_base.ITEMS_REL / "N0new01.json")
    (root / loop_base.ITEMS_REL / "171.json").unlink()
    assert g.verdict(*g.compare(before, g.snapshot(root, g.WATCH, IGNORE))) == ""


@pytest.mark.parametrize("rel", [
    "ops/loop/control/HALT",                     # declared stop sentinel
    "ops/loop/control/some_new_state.json",      # anything not tick-owned
    "ops/loop/control/loop_items_extra.json",    # no prefix bleed past the dir
    "moon_sync_outbox/2026-11-29-2100-from-MAIN-ORDER-to-EW-x.md",  # not an EW reply
    "moon_sync_outbox/stray.json",
])
def test_the_guard_still_catches_every_other_live_write(tmp_path, rel):
    root = _tree(tmp_path, TICK_WRITES)
    before = g.snapshot(root, g.WATCH, IGNORE)
    _touch(root / rel)
    assert "touched live tree state" in g.verdict(
        *g.compare(before, g.snapshot(root, g.WATCH, IGNORE)))


def test_conftest_installs_the_guard_with_the_tick_owned_ignores():
    src = (ROOT / "tests" / "conftest.py").read_text(encoding="ascii")
    assert "extra_ignore=ew_live_state.TICK_OWNED" in src
