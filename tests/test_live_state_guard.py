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
    (tmp_path / "ops").mkdir(parents=True, exist_ok=True)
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


# zoneflake2: gated run 3 still failed at the :19 tick on
# ops/loop/control/merge.lock/pid - the kit watch_lock (fleet_watch) is a
# DIRECTORY holding a pid file, built as .<name>.new.<hex>/ and renamed aside as
# .<name>.stale.<hex>/ on takeover, so the kit's "*.lock" glob never matches
# it. Every *_REL path constant of the tick's modules that sits under a watched
# root must be ignored unless it is listed here as read-only or must-watch.
import fleet_watch  # noqa: E402
import ew_loop  # noqa: E402
import handoff_lint  # noqa: E402
import loop_inbox  # noqa: E402
import loop_merge  # noqa: E402
import loop_roadmap  # noqa: E402
import usage_ledger  # noqa: E402

TICK_MODULES = (loop_base, loop_inbox, loop_merge, loop_roadmap, ew_loop, ledger_rotate,
                usage_ledger, handoff_lint)
NOT_TICK_OWNED = {
    Path(loop_base.HALT_REL).as_posix(): "declared stop sentinel: stays watched",
    Path(loop_base.CONTROL_REL).as_posix(): "the watched root itself",
    Path(loop_base.INBOX_REL).as_posix(): "inflow root: the tick only reads it",
    Path(loop_base.OUTBOX_REL).as_posix(): "root: only the tick's own notes (tested above)",
}


def _as_rel(v):
    if isinstance(v, tuple) and v and all(isinstance(x, str) for x in v):
        return Path(*v)
    return Path(v) if isinstance(v, (str, Path)) else None


def _watched_tick_constants():
    out = {}
    for mod in TICK_MODULES:
        for name, val in vars(mod).items():
            rel = _as_rel(val) if name.endswith("_REL") else None
            if rel is None:
                continue
            pos = rel.as_posix()
            if any(pos == w or pos.startswith(w + "/") for w in g.WATCH):
                out.setdefault(pos, f"{mod.__name__}.{name}")
    return out


def _probes(rel, name):
    """The files the tick can leave at `rel`: a watch lock is a pid dir plus
    the kit's new / stale side dirs; a suffix-less constant is a directory."""
    rel = Path(rel)
    if "LOCK" in name.rsplit(".", 1)[-1]:
        return [rel / "pid", rel.parent / f".{rel.name}.new.0f0f/pid",
                rel.parent / f".{rel.name}.stale.0f0f/pid"]
    if not rel.suffix:
        return [rel / "N0new01.json"]
    return [rel]


def test_the_sweep_sees_the_lock_constants():
    found = _watched_tick_constants()
    for rel in (loop_base.LOCK_REL, loop_base.MERGE_LOCK_REL, loop_base.ITEMS_REL):
        assert Path(rel).as_posix() in found


@pytest.mark.parametrize("rel,name", sorted(
    (r, n) for r, n in _watched_tick_constants().items() if r not in NOT_TICK_OWNED))
def test_every_watched_tick_path_constant_is_ignored(tmp_path, rel, name):
    root = _tree(tmp_path, [])
    before = g.snapshot(root, g.WATCH, IGNORE)
    for p in _probes(rel, name):
        _touch(root / p)
    msg = g.verdict(*g.compare(before, g.snapshot(root, g.WATCH, IGNORE)))
    assert msg == "", f"{name} ({rel}) is tick-written but watched: add it to TICK_OWNED"


@pytest.mark.parametrize("rel", [loop_base.MERGE_LOCK_REL, loop_base.LOCK_REL],
                         ids=lambda r: Path(r).name)
def test_a_held_or_released_watch_lock_is_not_a_failure(tmp_path, rel):
    root = _tree(tmp_path, TICK_WRITES)
    before = g.snapshot(root, g.WATCH, IGNORE)
    with fleet_watch.watch_lock(root / rel):
        assert (root / rel / "pid").is_file()
        assert g.verdict(*g.compare(before, g.snapshot(root, g.WATCH, IGNORE))) == ""
    held = g.snapshot(root, g.WATCH, IGNORE)
    with fleet_watch.watch_lock(root / rel):
        pass
    assert g.verdict(*g.compare(held, g.snapshot(root, g.WATCH, IGNORE))) == ""


def test_a_lock_dir_ignore_does_not_bleed_into_neighbours(tmp_path):
    root = _tree(tmp_path, TICK_WRITES)
    before = g.snapshot(root, g.WATCH, IGNORE)
    _touch(root / "ops/loop/control/merge.lockfile.json")
    _touch(root / "ops/loop/control/.merge.json")
    assert "touched live tree state" in g.verdict(
        *g.compare(before, g.snapshot(root, g.WATCH, IGNORE)))


# Plan 177: tools/ew_lane.py, tools/lane_samples.py and tools/eta.py write
# live control paths too (lane progress, the ETA log). Every control path they
# write must be a named *_REL constant, so the sweep below sees it; a control
# path literal outside a *_REL assignment fails the source scan.
import ast  # noqa: E402

import eta  # noqa: E402
import ew_lane  # noqa: E402
import lane_samples  # noqa: E402

LANE_TOOL_MODULES = (ew_lane, lane_samples, eta)
LANE_TOOL_WRITES = {  # what each tool writes under a watched root, by name
    "eta.TIMINGS_REL": Path("ops/loop/control/timings.jsonl"),
    "ew_lane.TIMINGS_REL": Path("ops/loop/control/timings.jsonl"),
    "ew_lane.PROGRESS_REL": Path("ops/loop/control/progress"),
    "ew_lane.LANES_REL": Path("ops/loop/control/lanes"),
}
_CONTROL_PARTS = ("ops/loop", "loop/control", "moon_sync_")
_CONTROL_WORDS = ("control", "moon_sync_inbox", "moon_sync_outbox")


def _watched_constants(mods):
    out = {}
    for mod in mods:
        for name, val in vars(mod).items():
            rel = _as_rel(val) if name.endswith("_REL") else None
            if rel is None:
                continue
            pos = rel.as_posix()
            if any(pos == w or pos.startswith(w + "/") for w in g.WATCH):
                out.setdefault(pos, f"{mod.__name__}.{name}")
    return out


def test_every_lane_tool_write_is_a_named_rel_constant():
    found = _watched_constants(LANE_TOOL_MODULES)
    for name, rel in LANE_TOOL_WRITES.items():
        mod, attr = name.split(".")
        assert Path(getattr(sys.modules[mod], attr)) == rel, name
        assert rel.as_posix() in found, name


def test_eta_log_is_built_from_its_rel_constant():
    assert eta.LOG == eta.ROOT / eta.TIMINGS_REL


def test_lane_samples_writes_nothing_in_the_tree(tmp_path):
    # its sidecar sits outside the checkout; an in-tree sidecar is refused
    assert lane_samples.begin(tmp_path, sidecar=tmp_path / "ops" / "loop") is None
    assert not (tmp_path / "ops").exists()


def _unnamed_control_literals(path):
    """String constants naming a live control path outside a *_REL assignment
    (docstrings and comments excluded): (line, value) pairs."""
    tree = ast.parse(path.read_text(encoding="ascii"))
    allowed = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and all(
                isinstance(t, ast.Name) and t.id.endswith("_REL") for t in node.targets):
            allowed.update(id(n) for n in ast.walk(node.value))
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                allowed.add(id(first.value))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and id(node) not in allowed:
            s = node.value.replace("\\", "/")
            if any(p in s for p in _CONTROL_PARTS) or s in _CONTROL_WORDS:
                bad.append((node.lineno, node.value))
    return bad


@pytest.mark.parametrize("mod", LANE_TOOL_MODULES, ids=lambda m: m.__name__)
def test_no_unnamed_control_path_in_lane_tools(mod):
    bad = _unnamed_control_literals(Path(mod.__file__))
    assert bad == [], f"{mod.__name__}: name these control paths as *_REL constants: {bad}"


def test_the_source_scan_catches_an_unnamed_write(tmp_path):
    src = tmp_path / "p177_probe.py"
    src.write_text('"""doc: ops/loop/control/x.json"""\n'
                   'X_REL = Path("ops/loop/control/a.json")\n'
                   'LOG = ROOT / "ops" / "loop" / "control" / "b.json"\n'
                   'OUT = "moon_sync_outbox/n.md"\n',
                   encoding="ascii", newline="\n")
    assert sorted({n for n, _ in _unnamed_control_literals(src)}) == [3, 4]


@pytest.mark.parametrize("rel,name", sorted(_watched_constants(LANE_TOOL_MODULES).items()))
def test_every_lane_tool_path_constant_is_ignored(tmp_path, rel, name):
    root = _tree(tmp_path, [])
    before = g.snapshot(root, g.WATCH, IGNORE)
    for p in _probes(rel, name):
        _touch(root / p)
    msg = g.verdict(*g.compare(before, g.snapshot(root, g.WATCH, IGNORE)))
    assert msg == "", f"{name} ({rel}) is lane-written but watched: add it to TICK_OWNED"
