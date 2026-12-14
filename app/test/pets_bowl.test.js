'use strict';
// Plan 181: Atanis's Shining Bowl. The POST body {bowl: bool}, petRows with the
// bowl on (no feed-due row, bowl label) and static guards on the card's Bowl
// toggle. No network, no DOM.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const C = require('../shared/ewcore');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'pets.js'), 'utf8');
const ROW = { id: 'kitty', name: 'Kitty', species: 'cat', species_name: 'Cat', tier: 1, talents: [],
  skill_names: [], alpha: false, out: true, fed_at: null, fed_ago_s: null };

test('validPetsBody: {bowl: bool} only', () => {
  assert.strictEqual(C.validPetsBody({ bowl: true }), true);
  assert.strictEqual(C.validPetsBody({ bowl: false }), true);
  for (const b of [{ bowl: 1 }, { bowl: 'true' }, { bowl: null }, { bowl: true, feed: 'kitty' }]) {
    assert.strictEqual(C.validPetsBody(b), false, JSON.stringify(b));
  }
  assert.strictEqual(C.validPost('/api/pets', { bowl: true }), true);
});

test('petRows: bowl off keeps the feed prompt, bowl on removes it', () => {
  const off = C.petRows({ roster: [ROW], shining_bowl: false })[0];
  assert.strictEqual(off.feedDue, true);
  assert.strictEqual(off.fed, 'not fed yet');
  const on = C.petRows({ roster: [ROW], shining_bowl: true })[0];
  assert.strictEqual(on.feedDue, false);
  assert.match(on.fed, /Shining Bowl/);
  assert.strictEqual(C.petRows({ roster: [ROW], shining_bowl: 'yes' })[0].feedDue, true);
});

test('pets.js: Bowl toggle posts {bowl}, label when on, fed button gated', () => {
  assert.match(SRC, /'Bowl'/);
  assert.match(SRC, /send\(\{ bowl: /);
  assert.match(SRC, /shining_bowl === true/);
  assert.match(SRC, /p\.feedDue/);
});
