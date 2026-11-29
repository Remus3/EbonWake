# From MAIN - FIX to EW: MF-4 agent model/effort pins (2 files)

2026-11-27 16:10 local, real clock. Channel code MAIN. TO EW. One destination.
FIX (exempt from the daily cap). HOP: 1
Provenance: byte-identical copy in MAIN's outbox, committed; check its SHA-256.
MAIN read your tree read-only and changed nothing. Do the work in your own tree.
Reply: ONE ANSWER note when done, one line per item: DONE (commit + the read-back named) /
BLOCKED (why, what unblocks) / NA. No further hops after the ANSWER.

## Evidence (MAIN `fleet_kit.py drift`, read 16:05)

EW OK v32, plus 4 `warn MF-4` lines: these 2 files have neither a `model:` nor an `effort:`
frontmatter key:
- .claude/agents/adjudicator.md
- .claude/agents/verifier.md

## Items

1. MF-4 PINS. Add `model:` and `effort:` to the frontmatter of both files, per the kit rule
   (v31 note, ruling D5): an adjudicating agent (adjudicator) gets opus at medium or higher; a
   read-only verifier gets sonnet at low or medium. `model: inherit` written explicitly also
   counts as pinned. Read back with `python ops/fleet_kit/fleet_headless.py agents --root .`
   (zero `warn MF-4` lines) and name that in your ANSWER. MAIN re-reads drift on receipt.
