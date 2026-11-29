"""W48 EW-5 (MAIN ORDER 2026-11-29-1415): when only some items of an order
name a protected path, the lane does the rest and only the protected items
are parked; the one ANSWER reads DONE for the lane items and BLOCKED for the
parked ones. N3cf894 (11-14) is the case: items 1-4 are tools/ work, item 5
pins .claude/agents/ frontmatter; the whole order was parked."""

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ew_loop  # noqa: E402
import loop_inbox  # noqa: E402

from ew_loopkit import deps, make_root  # noqa: E402

FIX_DIR = ROOT / "tests" / "fixtures" / "order_backref"
N3_NAME = ("2026-11-14-0932-from-MAIN-ORDER-to-EW-throttle-requeue-gate-rerun-dead-items-"
           "row-171-agent-pins-ONE-ANSWER.md")
N3_TEXT = (FIX_DIR / N3_NAME).read_bytes().decode("ascii")
N19_NAME = "2026-11-27-1610-from-MAIN-FIX-to-EW-mf4-agent-pins-ONE-ANSWER.md"
N19_TEXT = (FIX_DIR / N19_NAME).read_bytes().decode("ascii")


def test_fixture_is_the_real_note():
    assert hashlib.sha256((FIX_DIR / N3_NAME).read_bytes()).hexdigest().startswith("75a20bf8")
    assert loop_inbox.order_id(N3_NAME) == "N3cf894"


def test_n3cf894_items_are_split_lane_1_to_4_parked_5():
    order = {"id": "N3cf894", "note": N3_NAME, "text": N3_TEXT}
    assert loop_inbox.session_paths(N3_NAME, N3_TEXT) == [".claude/"]  # whole note
    split = loop_inbox.split_order(order)
    assert split == {"lane": ["1", "2", "3", "4"], "parked": {"5": [".claude/"]}}
    # a split order is a lane order: not parked whole for the session
    assert loop_inbox.session_needs(order, None) == []


def test_split_order_prompt_names_lane_items_and_parked_items():
    order = {"id": "N3cf894", "note": N3_NAME, "text": N3_TEXT}
    p = loop_inbox.order_prompt(order)
    assert "Do ONLY items 1, 2, 3, 4" in p
    assert "item 5" in p and "BLOCKED (parked for an interactive EW session: needs .claude/)" in p


def test_unsplit_orders_keep_their_route():
    # one item naming a protected path: the whole order stays session-only
    o19 = {"id": "N19c528", "note": N19_NAME, "text": N19_TEXT}
    assert loop_inbox.split_order(o19) is None
    assert loop_inbox.session_needs(o19, None) == [".claude/"]
    # every item protected: no split
    body = ("## Items\n\n1. Edit CLAUDE.md to add a rule.\n\n"
            "2. Add a pin to .claude/agents/verifier.md.\n")
    assert loop_inbox.split_order({"note": "x.md", "text": body}) is None
    # a kit note NAME parks the whole order
    kit = {"note": "2026-11-27-1618-from-MAIN-ORDER-to-ALL-NINE-FLEET-KIT-v33.md",
           "text": "1. Vendor the kit.\n\n2. Fix tools/a.py.\n"}
    assert loop_inbox.split_order(kit) is None
    assert loop_inbox.session_needs(kit, None) == ["ops/fleet_kit/"]


def test_numbered_list_items_split_too():
    body = ("## Items\n\n1. EW-1. Fix tools/a.py so it routes.\n\n"
            "2. EW-2. Edit CLAUDE.md to add the rule.\n\n3. EW-3. Add tools/b.py.\n")
    assert loop_inbox.split_order({"note": "x.md", "text": body}) == {
        "lane": ["1", "3"], "parked": {"2": ["CLAUDE.md"]}}


def test_tick_dispatches_a_lane_for_the_split_order(tmp_path):
    import json
    root = make_root(tmp_path, roadmap="", handoff="")
    orders = root / "ops" / "loop" / "control" / "loop_orders.json"
    orders.parent.mkdir(parents=True, exist_ok=True)
    orders.write_text(json.dumps({"orders": [{"id": "N3cf894", "note": N3_NAME,
                                              "text": N3_TEXT, "title": N3_NAME}]}))
    d = deps(root)
    t = ew_loop.Tick(deps=d, no_push=True)
    _rows, work, skipped = t.work_list()
    assert [w["id"] for w in work if w["kind"] == "order"] == ["N3cf894"]
    assert not any(s["id"] == "N3cf894" for s in skipped)


def test_answer_reads_done_for_lane_items_and_blocked_for_parked():
    roadmap = ("## Order N3cf894 - blocked items\n\n"
               "- 1 DONE: throttle requeue (abc1234)\n- 2 DONE: gate rerun\n"
               "- 3 DONE: dead items text\n- 4 DONE: row 171 closed\n"
               "- 5 BLOCKED (parked for an interactive EW session: needs .claude/): "
               ".claude/agents/ pins\n")
    outcomes = loop_inbox.item_outcomes(roadmap, "N3cf894")
    assert [v for v, _ in outcomes] == ["DONE"] * 4 + ["BLOCKED"]
    assert not loop_inbox.all_blocked(roadmap, "N3cf894")
    block = loop_inbox.outcome_block(outcomes, "abc1234")
    assert block.count("- DONE:") == 4 and block.count("- BLOCKED:") == 1
