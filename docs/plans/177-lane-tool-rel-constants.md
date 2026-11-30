# Plan 177 - suite-guard coverage of the lane tools' control writes

Status: built (lane build, 2026-11-29). ROADMAP row 177.

## Problem

The kit live-state guard (FLEET-COMMON 16 d) watches `ops/loop/control`,
`moon_sync_inbox` and `moon_sync_outbox`. `tests/ew_live_state.py` lists the
tick-owned files it ignores, and `tests/test_live_state_guard.py` sweeps every
`*_REL` constant of the tick modules so a new tick-written path cannot slip
past it. `tools/ew_lane.py`, `tools/lane_samples.py` and `tools/eta.py` wrote
control paths without `*_REL` names (eta built `timings.jsonl` from literal
parts; ew_lane's progress and lane-lock paths lived only inside kit calls), so
the sweep could not see a new path written there.

## Change

- `tools/eta.py`: `TIMINGS_REL = Path("ops/loop/control/timings.jsonl")`;
  `LOG = ROOT / TIMINGS_REL`.
- `tools/ew_lane.py`: `PROGRESS_REL` (kit `write_progress` target),
  `LANES_REL` (kit lane locks), `TIMINGS_REL = eta.TIMINGS_REL`. Declarative:
  the kit and eta remain the writers.
- `tools/lane_samples.py`: unchanged; it writes nothing in the tree (its
  sidecar sits outside the checkout and `in_tree` refuses an in-tree one).
- `tests/test_live_state_guard.py`:
  - the three modules' watched `*_REL` constants are enumerated and each is
    probed against the guard (kit IGNORE + TICK_OWNED);
  - a pinned map asserts the named writes exist with the expected paths;
  - an AST source scan fails on any string literal naming a control path
    (`ops/loop`, `loop/control`, `moon_sync_*`, or a bare `"control"` part)
    outside a `*_REL` assignment or a docstring - so a new unnamed write in
    any of the three tools fails the suite;
  - a probe file proves the scan catches such a write;
  - lane_samples is pinned to write nothing in the tree.

## Acceptance

Every control path the three tools write is a named `*_REL` constant, the
coverage test enumerates them, and an unnamed write fails it. Met.

## As-built deviations

1. lane_samples gets no `*_REL` constant.
   Decision: assert it writes nothing in the tree instead.
   Alternatives: name its sidecar files as `*_REL` (they are not repo-relative
   and not under a watched root, so the sweep would skip them anyway).
   Why: the row's premise for this tool was wrong - it writes only to the
   sidecar. Reverses if: lane_samples ever writes under a watched root.
2. "A new unnamed write fails it" is enforced by a source scan (AST over
   string literals), not by runtime write tracing.
   Alternatives: patch `open` / `atomic_write` during a lane dry run (misses
   kit-side writes and code paths the dry run skips).
   Why: deterministic, cheap, covers every code path. Reverses if: a tool
   starts building control paths from non-literal parts the scan cannot see.
3. The lane's v7 checklist could not go into the progress JSON: the lane may
   write the progress file only through `fleet_headless.py progress`, which
   has no checklist field; remaining steps rode in the step text. Reverses
   if: the kit progress CLI gains a checklist argument.
