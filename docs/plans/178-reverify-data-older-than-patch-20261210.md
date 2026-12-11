# Plan 178 - Re-verify data files older than patch 2026-12-10

Status: proposed. Source: research 0057 (data freshness, W49-4).

## Problem

Newest official NA patch is 2026-12-10. Every dated file in server/ew/data/
is older, the newest being dst_windows.json (2026-11-24); the oldest are
pets.json, tracks/fughar_journal.json (2025-07-25), market_rules.json and
weight_sources.json (2025-08-06). Plan 174 flags this; nothing re-checks it.

## Scope

Re-check against the official patch notes (plan 085 verifier, suggest-only,
read-only fetch) and update `verified` only where the row is confirmed:

1. Dated: brackets, cp_milestones, drop_buffs, dst_windows, grind_spots,
   imperial_boxes, market_items, market_rules, mounts, pets, weekly_content,
   weight_sources, world_bosses_na, xp_buffs, tracks/emma_bartali,
   tracks/fughar_journal, tracks/gear_roadmap, tracks/graduation_readiness,
   tracks/igor_bartali.
2. No date (boolean or no flags): enhance_rates, loot_tables, caphras,
   boss_crystal, xp_books, xp_epochs, reward_seals, today_cues, reset_rules,
   fame_tiers, daynight, event_currency, known_issues, ocr_regions,
   maintenance, olvia_semesters, signal_hints; decide per file whether to
   add an ISO `verified` date so the next freshness step can read it.
3. Priority: world_bosses_na, weekly_content, grind_spots, drop_buffs (the
   2026-12-10 patch touched night lighting, Central Market and worker skills).

## Tests

Failing test first: each file named in scope 1 carries a `verified` date on
or after the patch date once re-checked; a changed number needs a fixture.

## Depends-on

None

## As-built deviations

- Decision: no `verified` date bumped; no data file changed; no test added.
  Cause: the official 2026-12-10 patch notes could not be fetched in this
  lane (web fetch permission denied), and local fixtures only cover the
  2026-10-08 notes. Stamping a date without reading the notes would assert
  a check that did not happen.
  Alternatives: stamp all 19 files on the research 0057 summary (rejected:
  summary is not the notes); drop the plan (rejected: still needed).
  Reverses if: a lane with fetch access reads notes 10931, adds a fixture
  under tests/fixtures/notices/, and bumps only confirmed rows (priority:
  world_bosses_na, weekly_content, grind_spots, drop_buffs).
