# Plan 179 - Olvia Class 4 early end (2026-12-17) and Class 5 placeholder

Status: proposed. Source: research 0058 (official Patch Notes 2026-12-10).

## Problem

The official 2026-12-10 notes moved the end of Olvia Academy Class 4 from
2027-02-25 to before the 2026-12-17 maintenance; weekly quests end 2026-12-16
23:59; unfinished Families auto-graduate in that maintenance; Class 4 course
quests reset; Class 5 enrolment opens when Class 4 ends. olvia_semesters.json
(plan 170) still holds 2027-02-25 / 2027-02-24, so the plan 024 deadline pill,
the stale-progress reset and the level-60 ETA compare against a window that
closes in 5 days.

## Scope

1. Failing test first: with the notes' dates the semester end is 2026-12-17
   07:00 UTC and weekly quests end 2026-12-16 23:59, `verified` is an ISO date.
2. Update the row (end_utc, weekly_quests_end_utc, source = official notes
   2026-12-10, verified 2026-12-12); keep the maintenance-slot time assumption
   noted.
3. Add a Class 5 row (number 5, start = Class 4 end, end unknown, needs_level
   unknown) so the reader shows "Class 5 enrolment opens, dates TBA" instead of
   no semester.
4. Auto-graduation reset (plan 170) fires on the 2026-12-17 maintenance; add a
   fixture for that boundary.

## Depends-on

170

## Tests

Plan 170 test file: dates above, the Class 5 placeholder, reset at the 12-17
boundary.

## As-built deviations

- `verified` accepts false or an ISO date string (was bool only). Alternatives:
  keep bool and add a separate `verified_on` field. Why: scope item 1 asks for an
  ISO date; one field is simpler. Plan 024 deadline rows still get a bool
  (`bool(verified)`) because levels.py validates those as bool. Reverses if:
  levels.py adopts date-valued `verified` for deadline rows.
- Class 5 is an optional `placeholder: true` row with null end, quests end and
  needs_level; it emits no plan 024 deadline row and brief() returns
  `tba: true` with null end fields. Alternative: omit the row until announced
  (loses the "dates TBA" reader state). Reverses if: Class 5 dates are published
  (replace the row with real values and drop `placeholder`).
- The 12-17 digest shows one row ("Class 4 ends, lectures reset; Class 5 TBA");
  the Class 4 "ends" row is suppressed when a placeholder starts at that
  boundary, to avoid two rows for one maintenance.
