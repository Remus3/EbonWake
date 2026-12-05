"""W49-2 (order N9a2244): a patch newer than the verified data queues ONE lane-data
item naming the flagged rows, capped at one per patch date.

The server writes patch_flag.json beside its state file; tools/loop_roadmap.patch_items
turns it into a data hand-off item. Fixture dicts and tmp_path only."""

import json
import sys
from pathlib import Path

from server.ew import dataverdicts, eventnotices

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import loop_base  # noqa: E402
import loop_roadmap  # noqa: E402

T0 = 1_793_000_000.0
OLD = "[Updates] Patch Notes - October 29, 2026"
NEW = "[Updates] Patch Notes - December 10, 2026"


def _listed(no, title):
    return {"group_no": no, "title": title, "url": eventnotices.detail_url(no), "stamp": None,
            "board": 2}


def _note(no, title):
    return {"group_no": no, "title": title, "url": eventnotices.detail_url(no), "stamp": None,
            "fetched_at": T0, "text": "nothing hinted here"}


def _svc(tmp_path, listed):
    return dataverdicts.VerdictService(lambda: [_note(10700, OLD)], path=tmp_path / "v.json",
                                       clock=lambda: T0, listed=lambda: listed)


def test_flag_file_written_when_patch_newer(tmp_path):
    _svc(tmp_path, [_listed(10800, NEW)]).signal()
    doc = json.loads((tmp_path / "patch_flag.json").read_text())
    assert doc["patch"] == {"date": "2026-12-10"} and doc["rows"]


def test_flag_written_when_verdict_date_is_none(tmp_path):
    svc = _svc(tmp_path, [])
    hinted = svc.hints()["hinted"]
    assert hinted
    vs = {k: {"date": None} for k in hinted}
    assert not (tmp_path / "patch_flag.json").exists()  # missing file: write still happens
    svc._write_flag({"date": "2026-12-10"}, vs)
    doc = json.loads((tmp_path / "patch_flag.json").read_text())
    assert doc["patch"] == {"date": "2026-12-10"} and set(hinted) <= set(doc["rows"])


def test_flag_file_cleared_when_not_newer(tmp_path):
    _svc(tmp_path, [_listed(10800, NEW)]).signal()
    _svc(tmp_path, [_listed(10700, OLD)]).signal()
    doc = json.loads((tmp_path / "patch_flag.json").read_text())
    assert doc == {"patch": None, "rows": []}


def test_patch_items_one_data_item_per_patch_date(tmp_path):
    flag = tmp_path / "ops" / "runtime"
    flag.mkdir(parents=True)
    doc = {"patch": {"date": "2026-12-10"}, "rows": ["b.json#y", "a.json#x", "a.json#x"]}
    (flag / "patch_flag.json").write_text(json.dumps(doc))
    items = loop_roadmap.patch_items(tmp_path)
    assert len(items) == 1 and items[0]["skip"] is None
    assert "a.json#x, b.json#y" in items[0]["text"] and "2026-12-10" in items[0]["text"]
    assert loop_base.route_kind({"kind": "handoff", "id": items[0]["id"]}) == "data"
    assert loop_roadmap.patch_items(tmp_path) == items  # stable id across ticks
    doc["patch"]["date"] = "2026-12-17"
    (flag / "patch_flag.json").write_text(json.dumps(doc))
    assert loop_roadmap.patch_items(tmp_path)[0]["id"] != items[0]["id"]


def test_patch_items_quiet_without_flag_or_rows(tmp_path):
    assert loop_roadmap.patch_items(tmp_path) == []
    flag = tmp_path / "ops" / "runtime"
    flag.mkdir(parents=True)
    for body in ('{"patch": null, "rows": []}', '[]', 'junk',
                 '{"patch": {"date": "2026-12-10"}, "rows": []}',
                 '{"patch": {"date": "x"}, "rows": ["a.json#x"]}'):
        (flag / "patch_flag.json").write_text(body)
        assert loop_roadmap.patch_items(tmp_path) == []
