"""W48 EW-6 (MAIN ORDER 2026-11-29-1415): lint the hand-off against the loop
state. For each lane (`lane-N`) or loop item (`row NNN`, `N1a2b3c`,
`H1a2b3c`) that a hand-off paragraph calls running, read
ops/loop/control/progress/lane-N.json and ops/loop/control/loop_items/<id>.json
and print one line per mismatch. The loop tick calls `mismatches` and writes
the count into inbox_status.json (`handoff_mismatches`).

Session 46 found the hand-off calling lane-0 / row 171 running for 3 weeks
while lane-0 read done and row 171 read gave-up.

Usage: python tools/handoff_lint.py [--root DIR]   (rc 0 always; lines on stdout)
Stdlib only, read-only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HANDOFF = "EW-NEXT-SESSION.txt"
PROGRESS_REL = Path("ops/loop/control/progress")
ITEMS_REL = Path("ops/loop/control/loop_items")
IN_FLIGHT = ("dispatched", "ran", "committed")  # loop_base.IN_FLIGHT

# a paragraph: blank-line separated, or a new top-level bullet
_PARA = re.compile(r"\n\s*\n|\n(?=[-*] )")
# "running" words; a past tense ("was running", "were dispatched") is a record
_RUNNING = re.compile(r"(?<!was )(?<!were )\b(?:running|in flight|in-flight|"
                      r"dispatched|holds it|holding it)\b", re.I)
_LANE = re.compile(r"\blane-(\d+)\b")
_ROW = re.compile(r"\brow (\d{1,4})\b", re.I)
_ORDER = re.compile(r"\b([NH][0-9a-f]{6})\b")


def _read_json(path):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def claims(text):
    """[(kind, id)] that a hand-off paragraph calls running, first-seen order,
    deduped. kind is "lane" or "item"."""
    out = []
    for para in _PARA.split(text or ""):
        if not _RUNNING.search(para):
            continue
        refs = [("lane", m.group(1)) for m in _LANE.finditer(para)]
        refs += [("item", f"{int(m.group(1)):03d}") for m in _ROW.finditer(para)]
        refs += [("item", m.group(1)) for m in _ORDER.finditer(para)]
        for ref in refs:
            if ref not in out:
                out.append(ref)
    return out


def mismatches(root, text=None):
    """One line per hand-off running claim the loop state contradicts."""
    root = Path(root)
    if text is None:
        try:
            text = (root / HANDOFF).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
    lines = []
    for kind, ident in claims(text):
        if kind == "lane":
            doc = _read_json(root / PROGRESS_REL / f"lane-{ident}.json")
            status = (doc or {}).get("status") or "missing"
            if status != "running":
                lines.append(f"hand-off calls lane-{ident} running; "
                             f"progress/lane-{ident}.json reads {status}")
        else:
            doc = _read_json(root / ITEMS_REL / f"{ident}.json")
            if doc is None:
                continue  # not a loop item (a plan number, a note id): no claim to check
            state = doc.get("state") or "missing"
            if state not in IN_FLIGHT:
                lines.append(f"hand-off calls item {ident} running; "
                             f"loop_items/{ident}.json reads {state}")
    return lines


def write_count(root, status_path):
    """The loop tick's call: store `handoff_mismatches` beside the kit fields
    of inbox_status.json (atomic; a missing or bad file is left alone) and
    return the mismatch lines."""
    found = mismatches(root)
    status_path = Path(status_path)
    doc = _read_json(status_path)
    if doc is not None:
        tmp = status_path.with_name(status_path.name + ".tmp")
        tmp.write_text(json.dumps(dict(doc, handoff_mismatches=len(found)), indent=1),
                       encoding="ascii", newline="\n")
        tmp.replace(status_path)
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args(argv)
    found = mismatches(args.root)
    for line in found:
        print(line)
    print(f"handoff_lint: {len(found)} mismatch(es)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
