"""Order Ne6d63f (Fleet Insights W50): daily patch-flag refresh by the tick (EW-1),
the dive's patch-notes fixture (EW-2), `done, scope not met` (EW-3)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import loop_roadmap  # noqa: E402
import loop_server  # noqa: E402
from ew_loopkit import ew_loop, make_root  # noqa: E402

NOW = 1_790_000_000.0
NEXT_DAY = NOW + 86400


def test_refresh_gets_signals_once_per_local_day(tmp_path):
    calls = []
    note = loop_server.refresh_patch_flag(tmp_path, NOW, fetch=lambda: calls.append(1))
    assert note.startswith("patch flag refreshed for ") and len(calls) == 1
    assert loop_server.refresh_patch_flag(tmp_path, NOW, fetch=lambda: calls.append(1)) is None
    assert len(calls) == 1  # a finished day is a no-op
    assert loop_server.refresh_patch_flag(tmp_path, NEXT_DAY, fetch=lambda: calls.append(1))
    assert len(calls) == 2


def test_refresh_retries_after_a_down_server_and_never_raises(tmp_path):
    def down():
        raise OSError("refused")
    assert "deferred" in loop_server.refresh_patch_flag(tmp_path, NOW, fetch=down)
    calls = []
    assert loop_server.refresh_patch_flag(tmp_path, NOW, fetch=lambda: calls.append(1))
    assert calls == [1]  # the failed day was not recorded


@pytest.mark.git
def test_tick_calls_the_refresh_but_a_dry_run_does_not(tmp_path):
    from ew_loopkit import deps
    root = make_root(tmp_path)
    calls = []
    d = deps(root, patch_refresh=lambda main, now: calls.append(now) or "patch flag refreshed")
    ew_loop.Tick(d, dry_run=True).run()
    assert calls == []
    ew_loop.Tick(d, no_push=True).run()
    assert calls == [NOW]


def test_deep_dive_prompt_orders_the_patch_notes_fixture(tmp_path):
    root = make_root(tmp_path, roadmap="", handoff="")
    text = ew_loop.deep_dive_prompt(root, "20261213", 2, {})
    assert "tests/fixtures/notices/patch-" in text and "cite that exact path" in text


PLAN_NOTHING = ("# Plan 1 - x\n\n## As-built deviations\n\n- Decision: no `verified` date "
                "bumped; no data file changed; no test added.\n  Cause: fetch denied.\n")
PLAN_CHANGED = ("# Plan 1 - x\n\n## As-built deviations\n\n- Decision: stamped three files.\n"
                "- Second: no test file changed.\n")


def test_scope_not_met_reads_the_as_built_note():
    assert loop_roadmap.scope_not_met(PLAN_NOTHING) is True
    assert loop_roadmap.scope_not_met("## As-built deviations\n\nNothing changed.\n") is True
    assert loop_roadmap.scope_not_met(PLAN_CHANGED) is False  # only the first bullet counts
    assert loop_roadmap.scope_not_met("# Plan\n\nno section\n") is False
    assert loop_roadmap.scope_not_met(None) is False


def test_followup_row_is_appended_once_with_the_next_id():
    text = "| 001 | a | [x] done |\n| 002 | b | [x] done |\n\nprose\n"
    out = loop_roadmap.add_followup_row(text, "002", "b")
    rows = loop_roadmap.roadmap_rows(out)
    assert [r["id"] for r in rows] == ["001", "002", "003"] and rows[2]["open"]
    assert "Follow-up to plan 002" in out
    assert loop_roadmap.add_followup_row(out, "002", "b") == out  # idempotent


def test_plan_178_row_is_done_scope_not_met_with_a_followup_queued():
    text = (ROOT / "docs" / "plans" / "ROADMAP.md").read_text(encoding="utf-8")
    rows = {r["id"]: r for r in loop_roadmap.roadmap_rows(text)}
    assert rows["178"]["status"].startswith("[x] done, scope not met")
    assert rows["180"]["open"] and "Follow-up to plan 178" in rows["180"]["title"]
    plan = next((ROOT / "docs" / "plans").glob("178-*.md")).read_text(encoding="utf-8")
    assert loop_roadmap.scope_not_met(plan) is True
