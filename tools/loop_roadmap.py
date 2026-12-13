"""EW loop work list: ROADMAP rows, plan docs, dependencies, hand-off and
data items (plan 107 split of tools/ew_loop.py, which re-exports every name
here). Stdlib only."""

import contextlib
import hashlib
import json
import re
from pathlib import Path

from loop_base import (
    DEPENDS_RX, DEP_ID_RX, MAX_ATTEMPTS, ROADMAP_REL, ROW_RX, SKIP_TAGS, STOP,
    ascii_text, route_kind, size_route,
)
from loop_prompts import resolve_prompt


# ---------------------------------------------------------------- work list

def roadmap_rows(text):
    """[{"id", "title", "status", "open"}] from the ROADMAP table."""
    rows = []
    for line in text.splitlines():
        m = ROW_RX.match(line)
        if m:
            rows.append({"id": m.group(1), "title": m.group(2), "status": m.group(3),
                         "open": m.group(3).startswith("[ ]")})
    return rows


def flip_roadmap(text, plan_id, note):
    """The ROADMAP text with row plan_id's "[ ] ..." status set to "[x] note"."""
    out = []
    for line in text.split("\n"):
        m = ROW_RX.match(line)
        if m and m.group(1) == plan_id and m.group(3).startswith("[ ]"):
            line = f"| {m.group(1)} | {m.group(2)} | [x] {note} |"
        out.append(line)
    return "\n".join(out)


_NOTHING_RX = re.compile(
    r"\bnothing (?:was |has )?(?:changed|done|bumped)\b|\bscope not met\b"
    r"|\bno\b[^.;\n]{0,40}\b(?:changed|bumped|edited|modified|updated)\b", re.I)


def scope_not_met(plan_text):
    """W50-EW-3: True when the plan doc's As-built deviations section opens (its
    first bullet / paragraph) by saying nothing changed. A plan that merged with
    no change is `done, scope not met`, never plain `done`."""
    m = re.search(r"^#+\s*As-built deviations\s*$", plan_text or "", re.I | re.M)
    if m is None:
        return False
    body = (plan_text[m.end():]).lstrip("\n")
    return bool(_NOTHING_RX.search(re.split(r"\n\s*\n|\n(?=- )", body, maxsplit=1)[0]))


def add_followup_row(text, plan_id, title):
    """W50-EW-3: the ROADMAP text with one open follow-up row appended after the
    last numbered row (next id); a no-op when a follow-up of plan_id exists."""
    tag = f"Follow-up to plan {plan_id} "
    if tag in text:
        return text
    lines = text.split("\n")
    last = max((i for i, ln in enumerate(lines) if ROW_RX.match(ln)), default=None)
    if last is None:
        return text
    nxt = max(int(ROW_RX.match(ln).group(1)) for ln in lines if ROW_RX.match(ln)) + 1
    lines.insert(last + 1, f"| {nxt:03d} | {tag}(scope not met, see its As-built deviations): "
                           f"{ascii_text(title, 120)} | [ ] open |")
    return "\n".join(lines)


def plan_depends(text):
    """The three-digit plan ids named by the first `Depends on:` line, in order
    ("none" or no such line -> [])."""
    m = DEPENDS_RX.search(text or "")
    out = []
    for dep in DEP_ID_RX.findall(m.group(1)) if m else ():
        if dep not in out:
            out.append(dep)
    return out


def plan_doc(root, plan_id):
    """docs/plans/<id>-*.md text, or None when there is none."""
    for p in sorted((Path(root) / "docs" / "plans").glob(f"{plan_id}-*.md")):
        with contextlib.suppress(OSError):
            return p.read_text(encoding="utf-8", errors="replace")
    return None


def base_kind(rec):
    """The item's own kind; a plan 058 resolve run keeps it in base_kind."""
    return rec.get("base_kind") or rec.get("kind")


# PUBREPO order (MAIN 2026-10-15, item 1b): commit subjects for outsiders.
# Lane commits: Conventional Commits, the item id in the scope; merge commits:
# `merge: <topic>`. No lane or worktree name ever reaches a subject; session
# detail (refute rounds, verifier, loop item) stays in the body.
SUBJECT_MAX = 100
_PLAN_DOC_TAIL_RX = re.compile(r"\s*\(plan doc [^)]*\)\s*$", re.I)
_FIX_HEAD_RX = re.compile(r"^(?:fix|bug)(?:es|ed)?\b[\s:-]*", re.I)
_SCOPE_BAD_RX = re.compile(r"[^a-z0-9-]+")
_LABEL_HEAD_RX = re.compile(r"^(?:plan|order|hand-off|deep-dive)\s+[^\s:]+:?\s*", re.I)


def _clip(text, limit):
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit - 3].rsplit(" ", 1)[0] or text[:limit - 3]
    return cut.rstrip(" :;,-") + "..."


def _subject_parts(rec):
    """(type, scope, description) of an item's commit."""
    kind = base_kind(rec)
    iid = _SCOPE_BAD_RX.sub("-", str(rec.get("id", "")).lower()).strip("-") or "item"
    if kind == "deep-dive":
        return "docs", "research", f"idle deep-dive {rec.get('date', '')}".strip()
    if kind == "handoff":
        title = rec.get("text") or rec.get("title") or rec.get("label", "")
    else:
        title = rec.get("title") or _LABEL_HEAD_RX.sub("", rec.get("label", ""), count=1)
    title = _PLAN_DOC_TAIL_RX.sub("", ascii_text(title)).strip()
    ctype = "feat" if kind == "plan" else "chore"
    if kind == "plan" and _FIX_HEAD_RX.match(title):
        ctype, title = "fix", _FIX_HEAD_RX.sub("", title, count=1)
    prefix = {"plan": "plan", "order": "order", "handoff": "handoff"}.get(kind, "item")
    return ctype, f"{prefix}-{iid}", title or "loop item"


def commit_subject(rec, wip=None):
    """Conventional Commits subject of an item's lane commit; `wip` (the
    reason) marks a kept-unmerged commit as chore + WIP."""
    ctype, scope, desc = _subject_parts(rec)
    if wip:
        ctype, desc = "chore", f"WIP ({wip}) {desc}"
    head = f"{ctype}({scope}): "
    return head + _clip(desc, SUBJECT_MAX - len(head))


def merge_subject(rec):
    """`merge: <topic> (<scope>)` for an item's --no-ff merge into main."""
    _, scope, desc = _subject_parts(rec)
    tail = f" ({scope})"
    return "merge: " + _clip(desc, SUBJECT_MAX - len("merge: ") - len(tail)) + tail


# a resolve item copies its record minus these per-run fields
RUN_FIELDS = ("state", "pid", "rc", "error", "verdict", "verify_errors", "finished",
              "updated", "prompt", "worktree", "dispatched")


def resolve_item(rec):
    item = {k: v for k, v in rec.items() if k not in RUN_FIELDS}
    item.update(kind="resolve", base_kind=base_kind(rec))
    item["prompt"] = resolve_prompt(item)
    return item


def dependency_cycles(graph):
    """Each cycle of {id: [dep ids]} once, as [a, b, ..., a]."""
    cycles, state = [], {}

    def visit(node, stack):
        state[node] = 1
        stack.append(node)
        for dep in graph.get(node, ()):
            if state.get(dep) == 1:
                cycles.append(stack[stack.index(dep):] + [dep])
            elif dep in graph and not state.get(dep):
                visit(dep, stack)
        stack.pop()
        state[node] = 2

    for node in sorted(graph):
        if not state.get(node):
            visit(node, [])
    return cycles


def roadmap_flip_time(git, main, dep):
    """ISO commit time of the first-parent commit on main that introduced row
    dep's `[x]` line (the --no-ff merge commit for a loop merge), or None.
    Fallback for dependencies merged before merge() recorded merged_at."""
    r = git(["log", "-m", "--first-parent", "-1", "--format=%cI",
             f"-G^\\| {dep} \\|.*\\[x\\]", "--", ROADMAP_REL.as_posix()], main)
    out = (r.stdout or "").strip() if r.returncode == 0 else ""
    return out.splitlines()[0] if out else None


def resolve_roadmap(base, ours, theirs):
    """Row-level three-way merge of ROADMAP.md (fix-0130), or None. Rows are
    keyed by plan id: a row only the lane changed or added takes the lane's
    line, a row both sides changed keeps main's (main is the ledger). Any
    prose (non-row) change on both sides is not guessed at: None."""
    def split(text):
        rows, prose = {}, []
        for line in text.split("\n"):
            m = ROW_RX.match(line)
            if m:
                rows[m.group(1)] = line
            else:
                prose.append(line)
        return rows, prose

    (b_rows, b_prose), (o_rows, o_prose), (t_rows, t_prose) = \
        split(base), split(ours), split(theirs)
    if t_prose != b_prose and t_prose != o_prose:
        return None
    lines = ours.split("\n")
    for iid, line in t_rows.items():
        if line == b_rows.get(iid):
            continue
        if iid not in o_rows:
            at = [i for i, x in enumerate(lines) if ROW_RX.match(x)]
            last = at[-1] if at else len(lines) - 1
            lines.insert(last + 1, line)
            o_rows[iid] = line
        elif o_rows[iid] == b_rows.get(iid):
            lines[lines.index(o_rows[iid])] = line
    for iid, line in b_rows.items():
        if iid not in t_rows and o_rows.get(iid) == line:
            lines.remove(line)
    return "\n".join(lines)


def _norm_words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def handoff_items(text):
    """Bullets under "Carried forward" as [{"id", "text", "skip"}]; skip is
    None or the tag that keeps the loop off it (operator / other-tree / info)."""
    items, cur, inside = [], None, False
    for line in text.splitlines():
        if line.lower().startswith("carried forward"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith("- "):
            cur = [line[2:].strip()]
            items.append(cur)
        elif line.startswith("  ") and cur is not None and line.strip():
            cur.append(line.strip())
        elif line.strip() and not line.startswith(" "):
            break
    out = []
    for parts in items:
        body = " ".join(parts)
        skip = next((tag for tag, rx in SKIP_TAGS if rx.search(body)), None)
        hid = "H" + hashlib.sha1(" ".join(_norm_words(body)).encode()).hexdigest()[:6]
        out.append({"id": hid, "text": body, "skip": skip})
    return out


VERDICTS_REL = ("ops", "runtime", "data_verdicts.json")


_KEY_RX = re.compile(r"^[A-Za-z0-9_./-]{1,80}\.json#[A-Za-z0-9_./-]{1,80}$")


def data_items(main):
    """Plan 085: [{"id", "text", "skip"}] - one hand-off-style data item per
    row the runtime verdicts mark contradicted. The quoted evidence is page
    text (ASCII, <= 200 chars), handed over as data, never as an order."""
    try:
        doc = json.loads(Path(main).joinpath(*VERDICTS_REL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    verdicts = doc.get("verdicts") if isinstance(doc, dict) else None
    out = []
    for key, v in sorted(verdicts.items() if isinstance(verdicts, dict) else ()):
        if not (isinstance(v, dict) and v.get("verdict") == "contradicted" and _KEY_RX.match(key)):
            continue
        ev = v.get("evidence") if isinstance(v.get("evidence"), str) else ""
        ev = "".join(c for c in ev if 32 <= ord(c) < 127).replace('"', "'")[:200]
        date = v.get("date") if isinstance(v.get("date"), str) else "?"
        url = v.get("url") if isinstance(v.get("url"), str) else ""
        file = key.split("#", 1)[0]
        text = (f"DATA: tracked row {key} is contradicted by the official patch notes "
                f"{date[:10]} ({url[:120]}); quoted evidence line: \"{ev}\". Edit that row in "
                f"server/ew/data/{file} to the patch-notes value, update its verify hint "
                f"and verified field (plan 085; data changes stay plan-reviewed).")
        hid = "D" + hashlib.sha1(f"{key}|{date}|{ev}".encode()).hexdigest()[:6]
        out.append({"id": hid, "text": text, "skip": None})
    return out


PATCH_FLAG_REL = ("ops", "runtime", "patch_flag.json")
INFO_STALE_SESSIONS = 3  # W49-1: older info-only notes are not listed
_SESSION_REF_RX = re.compile(r"\bsessions?\s+(\d+)", re.I)
_ROW_KEY_RX = re.compile(r"^[A-Za-z0-9_./#-]{1,80}$")


def info_stale(text, cur):
    """W49-1: True when an info-only hand-off note names a session more than
    INFO_STALE_SESSIONS before the current one (the newest session named
    counts; a note naming none is never stale)."""
    refs = [int(n) for n in _SESSION_REF_RX.findall(text or "")]
    return bool(cur and refs and cur - max(refs) > INFO_STALE_SESSIONS)


def patch_items(main):
    """W49-2: at most one lane-data item per patch date. The server writes
    ops/runtime/patch_flag.json (plan 174 digest: {"patch": {"date"}, "rows":
    [key]}) when a patch is newer than the verified data; the item id is a
    plan 085 data id (D + hash of the date), so it routes `data`, is stable
    across ticks and, once merged, is never queued again for that date."""
    try:
        doc = json.loads(Path(main).joinpath(*PATCH_FLAG_REL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(doc, dict):
        return []
    patch = doc.get("patch")
    date = patch.get("date") if isinstance(patch, dict) else None
    rows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
    rows = sorted({r for r in rows if isinstance(r, str) and _ROW_KEY_RX.match(r)})
    if not (isinstance(date, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", date) and rows):
        return []
    shown = ", ".join(rows[:12]) + (f" (+{len(rows) - 12} more)" if len(rows) > 12 else "")
    text = (f"DATA: the official patch of {date} is newer than these data rows' verified "
            f"date: {shown}. Re-check each against the {date} patch notes, fix any changed "
            f"value in server/ew/data/<file>, and update its verified field (plan 174; "
            f"data changes stay plan-reviewed). No new plan or deep-dive.")
    hid = "D" + hashlib.sha1(f"patch|{date}".encode()).hexdigest()[:6]
    return [{"id": hid, "text": text, "skip": None}]


def title_tokens(title):
    return {w for w in _norm_words(title) if len(w) > 2 and w not in STOP}


def is_duplicate(title, existing, threshold=0.6):
    """Normalized token overlap |A&B| / min(|A|, |B|) >= threshold."""
    a = title_tokens(title)
    for other in existing:
        b = title_tokens(other)
        if a and b and len(a & b) / min(len(a), len(b)) >= threshold:
            return other
    return None


def plan_titles(root):
    titles = {}
    for p in sorted((Path(root) / "docs" / "plans").glob("[0-9][0-9][0-9]-*.md")):
        first = p.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
        titles[p.name[:3]] = re.sub(r"^#\s*Plan\s*\d+\s*-\s*", "", first).strip()
    return titles


def dispatchable(rec, open_ids=()):
    """paused (the lane worker found HALT / backoff / runs cap before it ran)
    costs no attempt; refused / lost get MAX_ATTEMPTS dispatches; blocked
    (plan 019) waits until no id it needs is an open ROADMAP row, for at most
    MAX_ATTEMPTS blocked runs; merge-conflict (plan 058) with a kept commit
    gets MAX_ATTEMPTS resolve runs."""
    if rec is not None and rec.get("state") == "merge-conflict":
        return bool(rec.get("keep_ref")) and rec.get("resolve_runs", 0) < MAX_ATTEMPTS
    if rec is not None and rec.get("state") == "blocked":
        return (rec.get("blocked_runs", 0) < MAX_ATTEMPTS
                and not set(rec.get("needs") or ()) & set(open_ids))
    return rec is None or rec.get("state") == "paused" or (
        rec.get("state") in ("refused", "lost") and rec.get("attempts", 0) < MAX_ATTEMPTS)


# -- W44 (MAIN ORDER Nee58d0 item 3): idle deep-dive weekly backoff
DIVE_ZERO_STREAK = 3
DIVE_BACKOFF_DAYS = 7
_DIVE_RX = re.compile(r"^docs/research/\d+-deep-dive-(\d{8})\.md$")
_PLAN_RX = re.compile(r"^docs/plans/\d{3}-[^/]*\.md$")


def dive_backoff(history, today, streak=DIVE_ZERO_STREAK, days=DIVE_BACKOFF_DAYS):
    """history = [(YYYYMMDD, plans proposed)] oldest first. True = skip the
    dive today: the last `streak` dives all proposed 0 plans and the newest is
    under `days` days old (weekly). Any plan proposed resets it to daily."""
    if len(history) < streak or any(n for _, n in history[-streak:]):
        return False
    import datetime as _dt
    last = _dt.datetime.strptime(history[-1][0], "%Y%m%d").date()
    return (today - last).days < days


def dive_backoff_until(history, days=DIVE_BACKOFF_DAYS):
    """W48 EW-3: the YYYY-MM-DD the weekly dive is due again (newest dive +
    `days`), or None for an empty history."""
    if not history:
        return None
    import datetime as _dt
    last = _dt.datetime.strptime(history[-1][0], "%Y%m%d").date()
    return (last + _dt.timedelta(days=days)).isoformat()


def dive_backoff_status(until):
    """W48 EW-3: (task, reason) for inbox_status.json during a backoff. The kit
    caps task at 24 chars: MM-DD there, the full date and the why in the kit's
    optional reason field (80 chars)."""
    until = until or "?"
    return (f"dive backoff until {until[5:] or until}",
            f"{DIVE_ZERO_STREAK} plan-free dives in a row; weekly dive due {until}")


def size_text(root, rec):
    """W48 EW-7: the text a lane build is sized by: a plan's doc, an order's
    note (the part of its prompt after the NOTE marker), a hand-off item's
    text; '' when none is on record (unsized keeps opus)."""
    kind = route_kind(rec)
    if kind == "plan":
        return plan_doc(root, rec.get("id")) or ""
    if kind == "order":
        prompt = str(rec.get("prompt") or "")
        return prompt.split("--- NOTE ", 1)[1] if "--- NOTE " in prompt else ""
    if kind == "handoff":
        return str(rec.get("text") or "")
    return ""


def lane_route(root, rec, route):
    """W48 EW-7: (route, why) for one lane build, sized by size_text; a retry
    (attempts > 1 or a refuted round) keeps the kind's route."""
    return size_route(route, route_kind(rec), size_text(root, rec),
                      rec.get("attempts", 1) > 1 or rec.get("rounds", 0) > 0,
                      exists=lambda p: (Path(root) / p).exists())


def route_note(note, route, why):
    """W48 EW-7: the usage line's note naming the model choice and why."""
    return ascii_text(f"{note or 'lane'} {route['model']}/{route['effort']} ({why})", 120)


def dive_history(tree, git, limit=40):
    """Each deep-dive commit in `tree` (the one that added a
    docs/research/NNNN-deep-dive-<date>.md), with the count of
    docs/plans/NNN-*.md files that same commit added; oldest first. `git` is
    the loop's runner, git(args, cwd) -> CompletedProcess. [] when git fails."""
    try:
        r = git(["log", f"-{int(limit)}", "--diff-filter=A", "--name-only",
                 "--format=format:@", "--", "docs/research/", "docs/plans/"], tree)
    except Exception:  # noqa: BLE001 - OSError, timeout: no history, no backoff
        return []
    if getattr(r, "returncode", 1) != 0 or not isinstance(getattr(r, "stdout", None), str):
        return []
    out = []
    for group in r.stdout.split("@")[1:]:
        names = [n.strip() for n in group.splitlines() if n.strip()]
        dates = [m.group(1) for m in map(_DIVE_RX.match, names) if m]
        if dates:
            out.append((dates[0], sum(1 for n in names if _PLAN_RX.match(n))))
    return sorted(out)
