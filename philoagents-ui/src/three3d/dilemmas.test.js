import assert from 'node:assert/strict';
import test from 'node:test';
import { dailyDilemma, dailyGuests, openingDraft } from './dilemmas.js';
import { portraitById } from './philosophers.js';

test('the question changes at Beijing midnight, including New Year', () => {
  const midnight = Date.parse('2027-01-01T00:00:00+08:00');
  const before = dailyDilemma(midnight - 1);
  const after = dailyDilemma(midnight);
  assert.equal(before.date, '12 月 31 日');
  assert.equal(after.date, '1 月 1 日');
  assert.notEqual(before.title, after.title);
  assert.deepEqual(after, dailyDilemma(midnight + 86400000 - 1));
});

test('two weeks cover the cast and each choice makes an editable standalone message', () => {
  const topics = new Set();
  const guests = new Set();
  for (let day = 0; day < 14; day++) {
    const topic = dailyDilemma(day * 86400000);
    topics.add(topic.title);
    assert.equal(new Set(topic.choices).size, 3);
    assert.equal(new Set(topic.guests.map(([id]) => id)).size, 3);
    const all = dailyGuests(topic);
    assert.deepEqual(all.slice(0, 3), topic.guests);
    assert.deepEqual(new Set(all.map(([id]) => id)), new Set(portraitById.keys()));
    assert.equal(all.length, 12);
    const drafts = all.map(([id, angle]) => {
      const draft = openingDraft(topic, 1, id);
      assert.ok(draft.includes(angle) && draft.includes(topic.choices[1]));
      return draft;
    });
    assert.equal(new Set(drafts).size, 12);
    assert.throws(() => openingDraft(topic, 0, 'unknown'), RangeError);
    for (const [id, angle] of topic.guests) {
      assert.ok(portraitById.has(id) && angle);
      guests.add(id);
    }
    topic.choices.forEach((choice, index) => {
      const draft = openingDraft(topic, index);
      assert.ok(draft.includes(choice));
      assert.ok(draft.length <= 140);
      assert.ok(!draft.includes('undefined'));
    });
    assert.throws(() => openingDraft(topic, -1), RangeError);
  }
  assert.equal(topics.size, 14);
  assert.equal(guests.size, portraitById.size);
});
