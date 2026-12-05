"""Plan 085: runtime verdicts of hinted data rows against cached patch notes.

`notes()` yields the cached official patch-notes pages (plan 064's fetcher
keeps their text; this module never fetches). Each run checks every hinted
row (`patchverify`) against every cached page, oldest first: a newer
non-silent verdict replaces an older one, a silent page never erases a
confirmed / contradicted one. `checked_at` is the time of the run that
checked the row (bug PV: the page's fetch time never moved, since a stamped
page is never re-fetched). Verdicts persist in `ops/runtime/
data_verdicts.json` (atomic write), keyed `<file>#<row id>`, each carrying the
row fingerprint: once a lane edits the tracked row (value or hint) its old
verdict is dropped. Tracked data files are never written here.

Plan 174: `signal()` also compares the newest dated patch-notes title in plan
064's cached notice list (`listed`, no fetch) with the last checked page's date
and reports `newer` (suggest-only; it clears once a newer page is checked).
"""

import contextlib
import datetime as _dt
import threading
import time
from pathlib import Path

from . import patchverify
from .httpcache import read_json
from .store import atomic_write_json

STATE_FILE = Path(__file__).resolve().parents[2] / "ops" / "runtime" / "data_verdicts.json"
FLAG_FILE = "patch_flag.json"  # W49-2: beside STATE_FILE; read by tools/loop_roadmap
NOTES_TTL_S = 30
FIELDS = ("verdict", "evidence", "notice_no", "url", "date", "checked_at", "fp")


def _iso(at):
    return _dt.datetime.fromtimestamp(at, _dt.timezone.utc).replace(microsecond=0).isoformat()


def _order(v):
    return (v.get("date") or "", v.get("notice_no") or 0)


def _clean(v, fp):
    if not (isinstance(v, dict) and set(v) == set(FIELDS) and v["fp"] == fp
            and v["verdict"] in patchverify.VERDICTS):
        return None
    if not (isinstance(v["notice_no"], int) and not isinstance(v["notice_no"], bool)
            and isinstance(v["url"], str) and isinstance(v["checked_at"], str)):
        return None
    # `date` is compared with fresh verdicts' dates (`_order`): str or None only.
    if v["date"] is not None and not isinstance(v["date"], str):
        return None
    if v["evidence"] is not None and not isinstance(v["evidence"], str):
        return None
    return dict(v)


def apply(verdicts, hinted, note, checked):
    """Fold one cached note {group_no, title, url, stamp, fetched_at, text} into
    `verdicts` (in place), stamping every row it checks with `checked` (ISO);
    returns it."""
    date = patchverify.note_date(note["title"], note.get("stamp"))
    for key, r in patchverify.check(note["text"], note["title"], hinted).items():
        new = {"verdict": r["verdict"], "evidence": r["evidence"], "notice_no": note["group_no"],
               "url": note["url"], "date": date, "checked_at": checked, "fp": hinted[key]["fp"]}
        old = verdicts.get(key)
        if (old is None or old["verdict"] == "silent"
                or (new["verdict"] != "silent" and _order(new) >= _order(old))):
            verdicts[key] = new
        else:
            old["checked_at"] = checked  # kept, but checked against this page too
    return verdicts


def newest_patch(listed):
    """Plan 174: {date, title, notice_no, url} of the newest dated patch-notes title
    in plan 064's cached notice list (never a fetch), else None."""
    best = None
    for n in listed if isinstance(listed, list) else []:
        if not (isinstance(n, dict) and patchverify.is_patch_title(n.get("title"))
                and isinstance(n.get("group_no"), int) and not isinstance(n["group_no"], bool)):
            continue
        date = patchverify.note_date(n["title"], n.get("stamp"))
        if date is None:
            continue
        cand = {"date": date, "title": n["title"], "notice_no": n["group_no"],
                "url": n.get("url") if isinstance(n.get("url"), str) else ""}
        if best is None or (date, n["group_no"]) > (best["date"], best["notice_no"]):
            best = cand
    return best


def newer(last_notice, newest):
    """`newest` when its date is after the verifier's last-checked patch date; None
    when equal / older or either side is unknown (missing verifier state is quiet)."""
    verified = last_notice.get("date") if isinstance(last_notice, dict) else None
    if not (isinstance(verified, str) and isinstance(newest, dict)
            and isinstance(newest.get("date"), str)):
        return None
    return newest if newest["date"] > verified else None


class VerdictService:
    """GET /api/data/verdicts plus per-row lookups for the loaders (plan 085)."""

    def __init__(self, notes, path=STATE_FILE, data_dir=None, clock=time.time, listed=None):
        self.notes = notes
        self.listed = listed  # plan 174: () -> plan 064's cached notice list rows
        self.path = Path(path)
        self.data_dir = data_dir
        self.clock = clock
        self._lock = threading.Lock()
        self._hints = None
        self.error = None
        self._memo = None  # (notes signature, result)
        self._notes_at = None  # (read at, sorted notes)

    def hints(self):
        if self._hints is None:
            try:
                self._hints = patchverify.load(self.data_dir or patchverify.DATA_DIR)
                self.error = None
            except ValueError as e:
                self._hints, self.error = {"hinted": {}, "unchecked": []}, str(e)[:200]
        return self._hints

    def _notes(self):
        """Cached pages, re-read at most every NOTES_TTL_S: one grind / leveling view
        looks up ~25 rows and must not re-parse the page cache each time."""
        now = self.clock()
        if self._notes_at is not None and 0 <= now - self._notes_at[0] < NOTES_TTL_S:
            return self._notes_at[1]
        try:
            raw = self.notes() if self.notes is not None else []
        except Exception:  # noqa: BLE001 - a broken cache checks nothing, never a 500
            raw = []
        out = sorted((n for n in raw if isinstance(n, dict)),
                     key=lambda n: (patchverify.note_date(n["title"], n.get("stamp")) or "",
                                    n["group_no"]))
        self._notes_at = (now, out)
        return out

    def run(self):
        """Verdicts after folding every cached note; writes the state file only on change."""
        hints = self.hints()
        notes = self._notes()
        sig = tuple((n["group_no"], n["fetched_at"]) for n in notes)
        with self._lock:
            if self._memo is not None and self._memo[0] == sig:
                return self._memo[1]
            doc = read_json(self.path)
            doc = doc if isinstance(doc, dict) else {}
            prev = doc.get("verdicts") if isinstance(doc.get("verdicts"), dict) else {}
            verdicts = {}
            for k, h in hints["hinted"].items():
                c = _clean(prev.get(k), h["fp"])
                if c is not None:
                    verdicts[k] = c
            checked = _iso(self.clock())
            for n in notes:
                apply(verdicts, hints["hinted"], n, checked)
            last = doc.get("last_notice") if isinstance(doc.get("last_notice"), dict) else None
            if notes:
                n = notes[-1]
                last = {"notice_no": n["group_no"], "title": n["title"], "url": n["url"],
                        "date": patchverify.note_date(n["title"], n.get("stamp"))}
            out = {"verdicts": verdicts, "last_notice": last}
            if out != {"verdicts": prev, "last_notice": doc.get("last_notice")}:
                atomic_write_json(self.path, out)
            self._memo = (sig, out)
            return out

    def view(self):
        """{verdicts, unchecked, last_notice, error}; fingerprints stay internal."""
        res = self.run()
        return {"verdicts": {k: {f: v[f] for f in FIELDS if f != "fp"}
                             for k, v in sorted(res["verdicts"].items())},
                "unchecked": list(self.hints()["unchecked"]),
                "last_notice": res["last_notice"], "error": self.error}

    def verdict(self, key):
        """{verdict, date, evidence, url} of a confirmed / contradicted row, else None."""
        v = self.run()["verdicts"].get(key)
        if v is None or v["verdict"] == "silent":
            return None
        return {"verdict": v["verdict"], "date": v["date"], "evidence": v["evidence"],
                "url": v["url"]}

    def _write_flag(self, flag, vs):
        """W49-2: the loop's input (tools/loop_roadmap.patch_items). Rows = hinted rows
        with no verdict dated on / after the newest patch, plus unchecked rows. Written
        only on change; a failed write never breaks the signal."""
        rows = []
        if flag is not None:
            hints = self.hints()
            rows = sorted({k for k in hints["hinted"]
                           if ((vs.get(k) or {}).get("date") or "") < flag["date"]}
                          | set(hints["unchecked"]))
        doc = {"patch": {"date": flag["date"]} if flag else None, "rows": rows}
        with contextlib.suppress(Exception):
            flag_path = self.path.with_name(FLAG_FILE)
            if read_json(flag_path) != doc:
                atomic_write_json(flag_path, doc)

    def signal(self):
        """Plan 073 `data` row input."""
        res = self.run()
        vs = res["verdicts"]
        bad = sorted((k, v) for k, v in vs.items() if v["verdict"] == "contradicted")
        try:
            listed = self.listed() if self.listed is not None else []
        except Exception:  # noqa: BLE001 - a broken list cache flags nothing, never a 500
            listed = []
        flag = newer(res["last_notice"], newest_patch(listed))
        if flag is not None:
            flag = dict(flag, verified=res["last_notice"]["date"])
        self._write_flag(flag, vs)
        return {"error": self.error, "last_notice": res["last_notice"], "newer": flag,
                "confirmed": sum(v["verdict"] == "confirmed" for v in vs.values()),
                "unchecked": len(self.hints()["unchecked"]),
                "contradicted": [{"key": k, "evidence": v["evidence"], "date": v["date"]}
                                 for k, v in bad]}
