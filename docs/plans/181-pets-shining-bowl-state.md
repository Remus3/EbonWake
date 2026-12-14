# Plan 181 - Pets roster: Atanis's Shining Bowl state

## Why

Patch 2026-12-10 added Atanis's Shining Bowl: a treasure that keeps pets fed;
the pet UI shows an infinity buff instead of a feed button (fixture
tests/fixtures/notices/patch-20261210.txt). The pets roster (plan 043) tracks
feeding, so an operator who owns the bowl would keep seeing a feed prompt that
no longer applies.

## Scope

- pets roster: one operator-typed flag `shining_bowl` (default false) in the
  pets doc; when true, no feed-due prompt or Today row is produced for pets.
- pets.json: add the bowl as a sourced note row, verified date taken from the
  fixture above (the notice names the bowl; it states no feed numbers).
- Dashboard pets card: a "Bowl" toggle; a one-line label when on.
- Out of scope: Worker Skill Rework (EW has no worker data), market pricing of
  the bowl materials (not listable on the Central Market).

## Tests

- tests/test_pets_bowl.py: flag false keeps feed prompts; flag true removes
  them; flag survives a store round trip; pets.json row cites the notice.
- The patch text is read from tests/fixtures/notices/patch-20261210.txt only to
  assert the row's source string.

## Gates

ruff, targeted pytest, `npm test --prefix app`.

## As-built

- Store doc `pets` gains `shining_bowl` (bool; anything else reads false);
  every roster write keeps it. `POST /api/pets {"bowl": bool}` sets it.
- `GET /api/pets` adds `shining_bowl`, `feed_prompts` (names of the out pets;
  empty while the bowl is on), `bowl_rule` (the sourced row) and per-row
  `feed_due`.
- pets.json `bowl`: https notice URL (groupContentNo 10931), verified
  2026-12-14 (the fixture's read date), name, notice title, text without
  numbers. Validated when present.
- Card: "Bowl" checkbox under the goal ticks; one label when on; the per-pet
  "fed" button is hidden while the bowl is on.

## As-built deviations

1. No Today row change. Decision: none made. Alternatives: add a pets
   feed-due Today row so the flag has one to suppress. Why: grep found no
   pets-produced Today row or notify prompt in server/ or app/ (the only
   feed prompt is the card's per-pet "fed" button and label); inventing a new
   Today source is out of this plan's scope. The server's `feed_prompts` list
   is the single hook a future Today row must read. Reverses if: a plan adds
   a pets Today row (it must consume `feed_prompts`).
2. `bowl` in pets.json is optional to the validator (required by the test on
   the tracked file). Why: a hand-edited or older data file must not break
   the card. Reverses if: a later plan makes the bowl load-bearing.
3. No new EWCore export (bowl label built in pets.js from the view) so the
   pinned export list stays unchanged. Reverses if: another surface needs it.
