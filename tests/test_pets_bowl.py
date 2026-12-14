"""Plan 181: Atanis's Shining Bowl. One operator-typed flag `shining_bowl` in
the pets doc; when true no feed-due prompt is produced. The bowl row in
pets.json cites the 2026-12-10 patch notice. Nothing reads the game."""

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from server.ew import pets
from server.ew.store import Store

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "server" / "ew" / "data" / "pets.json"
NOTICE = REPO / "tests" / "fixtures" / "notices" / "patch-20261210.txt"
T0 = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.timezone.utc).timestamp()


def _svc(root):
    return pets.PetService(Store(root), clock=lambda: T0)


@pytest.fixture()
def svc(tmp_path):
    s = _svc(tmp_path / "store")
    s.add({"name": "Kitty", "species": "cat", "tier": 1, "out": True})
    s.add({"name": "Rex", "species": "dog", "tier": 2})
    return s


def test_flag_false_by_default_keeps_feed_prompts(svc):
    v = svc.view()
    assert v["shining_bowl"] is False
    assert v["feed_prompts"] == ["Kitty"]  # out pets only
    assert all(r["feed_due"] is True for r in v["roster"])


def test_flag_true_removes_feed_prompts(svc):
    v = svc.set_bowl(True)
    assert v["shining_bowl"] is True
    assert v["feed_prompts"] == []
    assert all(r["feed_due"] is False for r in v["roster"])
    v = svc.set_bowl(False)
    assert v["feed_prompts"] == ["Kitty"]


def test_flag_survives_a_store_round_trip(tmp_path, svc):
    svc.set_bowl(True)
    svc.add({"name": "Lamb", "species": "lamb", "tier": 1})  # other writes keep it
    svc.feed("kitty")
    v = _svc(tmp_path / "store").view()
    assert v["shining_bowl"] is True and len(v["roster"]) == 3


@pytest.mark.parametrize("bad", [1, "true", None, [], {}])
def test_flag_must_be_a_bool(svc, bad):
    with pytest.raises(ValueError, match="bool"):
        svc.set_bowl(bad)


def test_junk_flag_in_store_reads_false(tmp_path):
    st = Store(tmp_path / "store")
    st.put("pets", {"roster": [], "goals": [], "shining_bowl": "yes"})
    assert _svc(tmp_path / "store").view()["shining_bowl"] is False


def test_pets_json_bowl_row_cites_the_notice():
    notice = NOTICE.read_text(encoding="ascii")
    m = re.search(r"groupContentNo (\d+), read (\d{4}-\d{2}-\d{2})", notice)
    assert m and "Atanis's Shining Bowl" in notice
    bowl = pets.load_data()["bowl"]
    assert bowl["name"] == "Atanis's Shining Bowl"
    assert bowl["source"].startswith("https://")
    assert f"groupContentNo={m.group(1)}" in bowl["source"]
    assert bowl["verified"] == m.group(2)
    assert notice.splitlines()[0].startswith(bowl["notice"])
    assert "fed" in bowl["text"]
    assert not re.search(r"\d", bowl["text"])  # the notice states no feed numbers


def test_view_carries_the_bowl_rule(svc):
    rule = svc.view()["bowl_rule"]
    assert rule["name"] == "Atanis's Shining Bowl" and rule["source"].startswith("https://")


def test_bowl_row_is_validated(tmp_path):
    doc = json.loads(DATA.read_text(encoding="ascii"))
    doc["bowl"]["source"] = "http://insecure"
    p = tmp_path / "pets.json"
    p.write_text(json.dumps(doc), encoding="ascii")
    with pytest.raises(ValueError, match="bowl"):
        pets.load_data(p)


def test_broken_data_refuses_the_flag_write(tmp_path):
    p = tmp_path / "pets.json"
    p.write_text("{", encoding="ascii")
    s = pets.PetService(Store(tmp_path / "store"), clock=lambda: T0, data_path=p)
    assert s.view()["shining_bowl"] is False
    with pytest.raises(ValueError):
        s.set_bowl(True)


def test_post_route_maps_bowl():
    from server.ew import app as ewapp
    src = Path(ewapp.__file__).read_text(encoding="ascii")
    assert '"bowl": "set_bowl"' in src
