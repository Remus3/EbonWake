"""W48 EW-1 (MAIN ORDER 2026-11-29-1415): an order item that orders a change to
a back-referenced set ("both files", "these files", "each file") counts the
protected paths listed anywhere in the note body. N19c528 (the 11-27 MF-4 FIX)
listed two .claude/agents/ files under Evidence and said "Add ... to the
frontmatter of both files" in its item; the router missed it and a lane got it."""

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import loop_inbox  # noqa: E402

sp = loop_inbox.session_paths
FIX_NAME = "2026-11-27-1610-from-MAIN-FIX-to-EW-mf4-agent-pins-ONE-ANSWER.md"
# The real note bytes, copied into a fixture (a test never reads the live inbox).
FIX_FIXTURE = ROOT / "tests" / "fixtures" / "order_backref" / FIX_NAME
FIX_TEXT = FIX_FIXTURE.read_bytes().decode("ascii")


def test_fixture_is_the_real_note():
    assert hashlib.sha256(FIX_FIXTURE.read_bytes()).hexdigest().startswith("5169f874")
    assert loop_inbox.order_id(FIX_NAME) == "N19c528"


def test_n19c528_routes_to_session_only():
    # .claude/ from the back-reference; the kit path in the read-back command
    # is prose, not a listed target, so it does not add ops/fleet_kit/.
    assert sp(FIX_NAME, FIX_TEXT) == [".claude/"]
    assert loop_inbox.session_needs({"note": FIX_NAME, "text": FIX_TEXT}, None) == [".claude/"]


def test_each_and_these_back_references():
    body = ("## Evidence\n\n- CLAUDE.md\n- tools/a.py\n\n## Items\n\n"
            "1. Update each file with the new header.\n")
    assert sp("x.md", body) == ["CLAUDE.md"]
    body2 = body.replace("Update each file", "Edit these files")
    assert sp("x.md", body2) == ["CLAUDE.md"]


def test_back_reference_without_change_verb_does_not_count():
    body = "## Evidence\n\n- .claude/agents/a.md\n\n## Items\n\n1. Read both files.\n"
    assert sp("x.md", body) == []


def test_negated_back_reference_does_not_count():
    body = ("## Evidence\n\n- .claude/agents/a.md\n\n## Items\n\n"
            "1. Do not edit these files; fix tools/x.py.\n")
    assert sp("x.md", body) == []


def test_back_reference_with_no_listed_protected_path_does_not_count():
    body = ("## Evidence\n\n- tools/a.py\n- tools/b.py\n\n## Items\n\n"
            "1. Fix both files. Read back with python ops/fleet_kit/fleet_headless.py agents.\n")
    assert sp("x.md", body) == []
