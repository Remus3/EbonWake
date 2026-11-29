"""W48 EW-6 (MAIN ORDER 2026-11-29-1415): tools/handoff_lint.py prints one
line per lane / loop item the hand-off calls running that the loop state
contradicts; the tick writes the count into inbox_status.json."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ew_loop  # noqa: E402
import handoff_lint  # noqa: E402
import loop_base  # noqa: E402

from ew_loopkit import ROADMAP, deps, make_root  # noqa: E402

# the session-46 hand-off shape: lane-0 / row 171 called running for weeks
HANDOFF = """EW NEXT SESSION
SESSION: 46

Next action: row 171 (lane_samples.py status circular import). The loop
dispatched it to lane build (lane-0) at 2026-11-08 16:49 (fire 3127,
progress/lane-0.json running); do NOT run it by hand while the loop holds it.

Carried forward:
- NOTE: the lane-1 run (row 160) was running at session 44 /done; confirm.
- NOTE: loop item Hf9ac4b was dispatched AFTER it was done by hand.
- In flight: lane-2 on row 172 and order N3cf894.
"""


def _state(root, lanes=None, items=None):
    prog = root / "ops/loop/control/progress"
    its = root / "ops/loop/control/loop_items"
    prog.mkdir(parents=True, exist_ok=True)
    its.mkdir(parents=True, exist_ok=True)
    for i, status in (lanes or {}).items():
        (prog / f"lane-{i}.json").write_text(json.dumps({"task": f"lane-{i}", "status": status}))
    for iid, state in (items or {}).items():
        (its / f"{iid}.json").write_text(json.dumps({"id": iid, "state": state}))


def test_claims_skip_past_tense_records():
    assert handoff_lint.claims(HANDOFF) == [
        ("lane", "0"), ("item", "171"), ("lane", "2"), ("item", "172"), ("item", "N3cf894")]


def test_mismatches_one_line_each(tmp_path):
    _state(tmp_path, lanes={"0": "done", "2": "running"},
           items={"171": "gave-up", "172": "dispatched", "N3cf894": "merged", "160": "merged"})
    assert handoff_lint.mismatches(tmp_path, HANDOFF) == [
        "hand-off calls lane-0 running; progress/lane-0.json reads done",
        "hand-off calls item 171 running; loop_items/171.json reads gave-up",
        "hand-off calls item N3cf894 running; loop_items/N3cf894.json reads merged",
    ]


def test_missing_lane_file_is_a_mismatch_unknown_item_is_not(tmp_path):
    _state(tmp_path)
    assert handoff_lint.mismatches(tmp_path, "In flight: lane-1 on row 999.\n") == [
        "hand-off calls lane-1 running; progress/lane-1.json reads missing"]


def test_consistent_handoff_has_no_mismatch(tmp_path):
    _state(tmp_path, lanes={"0": "running"}, items={"171": "dispatched"})
    assert handoff_lint.mismatches(tmp_path, HANDOFF.split("Carried")[0]) == []


def test_in_flight_states_match_the_loop():
    assert handoff_lint.IN_FLIGHT == loop_base.IN_FLIGHT


def test_cli_prints_lines_and_count(tmp_path, capsys):
    (tmp_path / "EW-NEXT-SESSION.txt").write_text(HANDOFF)
    _state(tmp_path, lanes={"0": "done"})
    assert handoff_lint.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "handoff_lint: 2 mismatch(es)"  # lane-0 done, lane-2 missing


@pytest.mark.git
def test_tick_writes_the_mismatch_count_into_inbox_status(tmp_path):
    rm = ROADMAP.replace("[ ] open", "[x] done")
    root = make_root(tmp_path, roadmap=rm, handoff="")
    (root / "EW-NEXT-SESSION.txt").write_text(HANDOFF)
    _state(root, lanes={"0": "done", "2": "running"})
    d = deps(root)
    ew_loop.tick(deps=d, no_push=True)
    status = json.loads((root / "ops/loop/control/inbox_status.json").read_text())
    assert status["handoff_mismatches"] == 1
    loop = json.loads((root / "ops/loop/control/progress/loop.json").read_text())
    assert any("lane-0 running" in line for line in loop["log"])
