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

## As-built deviations

None yet.
