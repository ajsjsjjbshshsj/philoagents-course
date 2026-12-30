import test from 'node:test';
import assert from 'node:assert/strict';
import { portraitById } from './philosophers.js';
import { comparison, pairings } from './roundtableData.js';

test('curated discussions cover all twelve portraits exactly once', () => {
  const ids = pairings.flatMap(([,seats,question]) => {
    assert.equal(seats.length, 3);
    assert.ok(question.length > 0 && question.length <= 240);
    return seats;
  });
  assert.deepEqual(ids.sort(),[...portraitById.keys()].sort());
});

test('only actual speakers get positions; player messages stay off the comparison print', () => {
  const room = {guests:['marx','plato','kant'], topic:'工时', lines:[
    {speaker:'marx',point:'初见',line:'先问一句。',player:'私密插话'},
  ]};
  assert.equal(comparison(room),null);
  room.lines.push({speaker:'kant',line:'这是例外。',challenge:true,point:'承诺'});
  room.lines.push({speaker:'marx',line:'换个办法。',point:'修正'});
  const card = comparison(room);
  assert.deepEqual(card.seats.map(s=>s.point),['修正','承诺']);
  assert.equal(card.line,'这是例外。');
  assert.equal(comparison(room,0).line,'先问一句。');
  assert(!JSON.stringify(card).includes('私密插话'));
});
