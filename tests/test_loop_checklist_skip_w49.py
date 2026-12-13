"""W49-1 (order N9a2244): the loop checklist leaves out read-stamped items and
info-only notes older than 3 sessions, and counts them as checklist_skipped."""

import types

from ew_loopkit import ew_loop, make_root


def _tick(root, items):
    load = ew_loop.ew_lane._load
    d = types.SimpleNamespace(
        root=root, main_tree=root, clock=lambda: 1_790_000_000.0,
        estimate=lambda kind, default=None: 600.0,
        inbox=load("fleet_inbox", "ops/fleet_kit/fleet_inbox.py"),
        checklist=load("fleet_checklist", "ops/fleet_kit/fleet_checklist.py"))
    t = ew_loop.Tick(d)
    t.items = types.SimpleNamespace(all=lambda: items)
    return t


def test_read_stamped_gave_up_item_not_listed(tmp_path):
    root = make_root(tmp_path, roadmap="", handoff="SESSION: 47\n")
    items = {
        "171": {"id": "171", "title": "old", "state": "gave-up", "read": "2026-12-01"},
        "172": {"id": "172", "title": "live", "state": "gave-up"},
    }
    t = _tick(root, items)
    out = t.checklist([], [], [])
    assert [r["id"] for r in out] == ["172", "skipped"]
    assert t.checklist_skipped == 1


def test_old_info_note_skipped_recent_and_unnumbered_kept(tmp_path):
    root = make_root(tmp_path, roadmap="", handoff="SESSION: 47\n")
    skipped = [
        {"id": "Ha", "text": "NOTE: session 41 thing", "skip": "info"},
        {"id": "Hb", "text": "NOTE: session 44 thing", "skip": "info"},
        {"id": "Hc", "text": "NOTE: no session named", "skip": "info"},
        {"id": "Hd", "text": "OPERATOR: session 10 act", "skip": "operator"},
    ]
    t = _tick(root, {})
    out = t.checklist([], [], skipped)
    # W50-EW-4: every info / operator note is counted, none is a row
    assert [r["id"] for r in out] == ["skipped"]
    assert out[0]["task"] == "4 skipped"
    assert t.checklist_skipped == 4


def test_w50_summary_line_and_no_skipped_tagged_row(tmp_path):
    """W50-EW-4: live rows plus ONE 'N skipped' line; no row is tagged skipped."""
    root = make_root(tmp_path, roadmap="", handoff="SESSION: 47\n")
    skipped = [{"id": "Ha", "text": "NOTE: session 46 x", "skip": "info"},
               {"id": "Hb", "text": "OPERATOR: act", "skip": "operator"}]
    items = {"172": {"id": "172", "title": "live", "state": "gave-up"}}
    t = _tick(root, items)
    out = t.checklist([], [], skipped)
    assert [r["id"] for r in out] == ["172", "skipped"]
    assert out[1]["task"] == "2 skipped" and out[1]["state"] is None
    assert not any("skipped" in (r["state"] or "") for r in out)
    assert _tick(root, {}).checklist([], [], []) == []  # nothing skipped: no line


def test_info_stale_boundary():
    assert ew_loop.info_stale("session 44", 47) is False
    assert ew_loop.info_stale("session 43", 47) is True
    assert ew_loop.info_stale("session 30 and session 46", 47) is False
    assert ew_loop.info_stale("session 1", None) is False


def test_deep_dive_prompt_asks_the_data_freshness_question(tmp_path):
    root = make_root(tmp_path, roadmap="", handoff="")
    text = ew_loop.deep_dive_prompt(root, "20261210", 2, {})
    assert "## Data freshness" in text and "server/ew/data/" in text
    assert "FINDING" in text and "never a no-plan" in text
