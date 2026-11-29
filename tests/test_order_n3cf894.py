"""MAIN ORDER N3cf894 items 1-3: a request throttle requeues without an
attempt, a timeout-only red gate reruns its failing ids once (never three
review rounds), and dead loop items show in the status text. Every side
effect is injected; the tick tests build a throwaway git world under
tmp_path."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import ew_loop  # noqa: E402

from ew_loopkit import FakeSpawn, deps, git, git_world, isolate_git, make_root, real_git  # noqa: E402

NOW = 1_790_000_000.0
THROTTLE = "API Error: Anthropic is temporarily limiting requests, try again later"


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch):
    isolate_git(monkeypatch)


def _dispatched(root, iid="012", **extra):
    items = ew_loop.Items(root)
    items.put(dict({"id": iid, "kind": "plan", "state": "dispatched", "lane": "data",
                    "prompt": "p", "title": "t", "label": "l", "attempts": 1}, **extra))
    return items


def running():
    return [{"index": i, "state": "RUNNING", "lane": n}
            for i, n in enumerate(("build", "data", "review"))]


# ---------------------------------------------------------------- item 1

def test_throttle_is_a_limit_and_a_throttle():
    assert ew_loop.is_throttle(THROTTLE) and ew_loop.is_limit(THROTTLE)
    assert not ew_loop.is_throttle("usage limit reached") and not ew_loop.is_throttle(None)


def test_rc1_throttle_leaves_the_item_pending_without_an_attempt(tmp_path):
    root = make_root(tmp_path)
    items = _dispatched(root)

    def run_lane(lane, prompt, **kw):
        return {"rc": 1, "error": THROTTLE, "result": None, "worktree": "wt"}

    assert ew_loop.lane_worker("012", deps=deps(root), run_lane=run_lane) == 0
    rec = items.get("012")
    assert rec["state"] == "paused" and rec["attempts"] == 0
    assert rec["error"].startswith("paused: throttled:")
    assert ew_loop.dispatchable(rec)
    assert ew_loop.backoff_until(root) == NOW + ew_loop.BACKOFF_BASE_S


def test_raised_throttle_is_a_pause_too(tmp_path):
    root = make_root(tmp_path)
    items = _dispatched(root, attempts=2)

    def run_lane(lane, prompt, **kw):
        raise RuntimeError(THROTTLE)

    assert ew_loop.lane_worker("012", deps=deps(root), run_lane=run_lane) == 0
    rec = items.get("012")
    assert rec["state"] == "paused" and rec["attempts"] == 1 and ew_loop.dispatchable(rec)


def test_plain_rc1_still_counts_its_attempt(tmp_path):
    root = make_root(tmp_path)
    items = _dispatched(root)

    def run_lane(lane, prompt, **kw):
        return {"rc": 1, "error": "boom", "result": None, "worktree": "wt"}

    ew_loop.lane_worker("012", deps=deps(root), run_lane=run_lane)
    rec = items.get("012")
    assert rec["state"] == "ran" and rec["attempts"] == 1


@pytest.mark.git
def test_throttled_item_dispatches_on_the_first_tick_after_until(tmp_path):
    root = make_root(tmp_path, handoff="")
    _dispatched(root)
    ew_loop.lane_worker("012", deps=deps(root), run_lane=lambda lane, prompt, **kw: {
        "rc": 1, "error": THROTTLE, "result": None})
    until = ew_loop.backoff_until(root)
    assert until == NOW + ew_loop.BACKOFF_BASE_S
    clock = {"t": NOW + 60}
    d = deps(root, clock=lambda: clock["t"])
    doc = ew_loop.tick(deps=d, no_push=True)
    assert doc["state"] == "backoff" and d.seen["launch"] == []
    assert ew_loop.Items(root).get("012")["state"] == "paused"
    clock["t"] = until + 1
    ew_loop.tick(deps=d, no_push=True)
    assert d.seen["launch"][0] == "012"
    rec = ew_loop.Items(root).get("012")
    assert rec["state"] == "dispatched" and rec["attempts"] == 1


# ---------------------------------------------------------------- item 2

RED_TIMEOUT = ("python -m pytest -q rc=1\n....F..E\n"
               "FAILED tests/test_a.py::test_one - TimeoutError: timed out\n"
               "ERROR tests/test_b.py::test_two - TimeoutError\n"
               "1 failed, 1 error in 9.1s")
RED_REAL = ("python -m pytest -q rc=1\n"
            "FAILED tests/test_a.py::test_one - TimeoutError: timed out\n"
            "FAILED tests/test_c.py::test_three - AssertionError: 1 != 2\n")


def test_timeout_only_parses_the_failed_command_and_ids():
    cmd, ids = ew_loop.timeout_only(RED_TIMEOUT)
    assert cmd == "python -m pytest -q"
    assert ids == ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]
    assert ew_loop.timeout_only(RED_REAL) == (None, [])
    assert ew_loop.timeout_only("npm test --prefix app rc=1\nTimeoutError") == (None, [])
    assert ew_loop.timeout_only("python -m pytest -q rc=1\nno summary") == (None, [])
    assert ew_loop.timeout_only(None) == (None, [])


def _ci(tmp_path):
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(
        "jobs:\n  test:\n    steps:\n"
        "      - run: python -m ruff check server tools tests\n"
        "      - run: python -m pytest -q\n"
        "      - run: npm test --prefix app\n", newline="\n")
    return tmp_path


def test_rerun_runs_the_ids_alone_then_the_gates_after(tmp_path):
    cwd = _ci(tmp_path)
    calls = []

    def run(argv, cwd):
        calls.append(argv)
        return 0, "ok"

    ok, detail = ew_loop._rerun_gate(cwd, "python -m pytest -q", ["tests/test_a.py::t"], run=run)
    assert ok and detail == "ci gates green (1)"
    assert calls[0][1:] == ["-m", "pytest", "-q", "tests/test_a.py::t"]
    assert len(calls) == 2 and calls[1][-2:] == ["--prefix", "app"]


def test_rerun_red_reports_the_failed_command(tmp_path):
    cwd = _ci(tmp_path)
    ok, detail = ew_loop._rerun_gate(cwd, "python -m pytest -q", ["t::x"],
                                     run=lambda argv, cwd: (1, "FAILED t::x - TimeoutError"))
    assert not ok and detail.startswith("python -m pytest -q rc=1\n")
    assert ew_loop.timeout_only(detail)[1] == ["t::x"]


def _gate_world(tmp_path, rerun_result):
    root, wt = git_world(tmp_path)
    gates, reruns = [], []

    def gate_fn(cwd):
        gates.append(cwd)
        return False, RED_TIMEOUT

    def rerun(cwd, cmd, ids):
        reruns.append((cmd, ids))
        return rerun_result

    return root, wt, gates, reruns, dict(gates=gate_fn, rerun=rerun)


@pytest.mark.git
def test_timeout_only_red_reruns_once_and_merges_green(tmp_path):
    root, wt, gates, reruns, kw = _gate_world(tmp_path, (True, "ci gates green (1)"))
    sp = FakeSpawn([{"rc": 0, "error": None, "result": "fine\nVERDICT: PASS"}])
    ew_loop.tick(deps=deps(root, spawn=sp, git=real_git, lane_state=running, **kw),
                 no_push=True)
    rec = ew_loop.Items(root).get("012")
    assert len(gates) == 1 and len(reruns) == 1
    assert reruns[0][1] == ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]
    assert rec["state"] == "merged" and rec["rounds"] == 0
    assert any(s.startswith("gate rerun (timeout-only)") for s in rec["review_log"])
    assert git(root, "show", "main:feature.txt") == "work"


@pytest.mark.git
def test_timeout_again_is_infra_failed_with_no_fix_round(tmp_path):
    root, wt, gates, reruns, kw = _gate_world(
        tmp_path, (False, "python -m pytest -q rc=1\nFAILED tests/test_a.py::test_one - "
                          "TimeoutError"))
    sp = FakeSpawn()
    head = git(root, "rev-parse", "main")
    ew_loop.tick(deps=deps(root, spawn=sp, git=real_git, lane_state=running, **kw),
                 no_push=True)
    rec = ew_loop.Items(root).get("012")
    assert len(reruns) == 1 and sp.calls == []
    assert rec["state"] == "failed" and rec["verdict"] == "infra-failed"
    assert rec["rounds"] == 0 and rec["error"].startswith("infra-failed:")
    assert git(root, "rev-parse", "main") == head
    trees = json.loads((root / ew_loop.GATE_CACHE_REL).read_text())["trees"] \
        if (root / ew_loop.GATE_CACHE_REL).exists() else {}
    assert all(e["ok"] for e in trees.values())  # the red was never cached


# ---------------------------------------------------------------- item 3

def test_dead_items_counts_unread_gave_up_and_failed():
    old = ew_loop.iso(NOW - 3 * 86400 - 5)
    recs = {"a": {"id": "a", "state": "gave-up", "dispatched": ew_loop.iso(NOW)},
            "b": {"id": "b", "state": "failed", "finished": old},
            "c": {"id": "c", "state": "failed", "finished": old, "read": "x"},
            "d": {"id": "d", "state": "merged", "finished": old}}
    assert ew_loop.dead_items(recs, NOW) == (2, 3)
    assert ew_loop.dead_items({}, NOW) == (0, 0)
    assert ew_loop.dead_items_text(1, 0) == "dead items: 1, oldest 0 days"


def test_mark_read_is_idempotent(tmp_path):
    root = make_root(tmp_path)
    items = ew_loop.Items(root)
    items.put({"id": "H1", "state": "gave-up"})
    items.put({"id": "012", "state": "merged"})
    assert ew_loop.mark_read(root, "H1", clock=lambda: NOW) == ["H1"]
    assert ew_loop.mark_read(root, None, clock=lambda: NOW) == []
    assert items.get("H1")["read"] and "read" not in items.get("012")


def _status(root):
    return json.loads((root / "ops/loop/control/inbox_status.json").read_text())


@pytest.mark.git
def test_one_gave_up_item_shows_in_the_status_until_read(tmp_path):
    root = make_root(tmp_path, roadmap="", handoff="")
    ew_loop.Items(root).put({"id": "H1", "kind": "handoff", "state": "gave-up",
                             "dispatched": ew_loop.iso(NOW)})
    d = deps(root, lane_state=running)
    ew_loop.tick(deps=d, no_push=True)
    st = _status(root)
    assert st["state"] == "idle" and st["task"] == "dead items: 1, 0d"
    assert st["reason"].startswith("dead items: 1, oldest 0 days")
    ew_loop.mark_read(root, "H1")
    ew_loop.tick(deps=d, no_push=True)
    assert _status(root)["task"] == "Idle"


def test_read_cli_needs_an_id_or_all(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ew_loop, "ROOT", make_root(tmp_path))
    ew_loop.Items(ew_loop.ROOT).put({"id": "H1", "state": "failed"})
    assert ew_loop.main(["read", "--all"]) == 0
    assert capsys.readouterr().out.strip() == "read: H1"
    with pytest.raises(SystemExit):
        ew_loop.main(["read"])
