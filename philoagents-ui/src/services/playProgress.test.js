import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readPlay, writePlay } from './playProgress.js';

test('tab recovery isolates players and speakers and ignores damaged storage', () => {
  let player = 'one';
  let raw;
  globalThis.localStorage = { getItem: () => player };
  globalThis.sessionStorage = {
    setItem: (key, value) => { raw = { key, value }; },
    getItem: key => raw?.key === key ? raw.value : null,
    removeItem: () => { raw = null; },
  };
  writePlay('debate/plato', {round: 2});
  assert.equal(readPlay('debate/plato').round, 2);
  assert.equal(readPlay('debate/marx'), undefined);
  player = 'two';
  assert.equal(readPlay('debate/plato'), undefined);
  writePlay('debate/plato', null, 'one');
  player = 'one';
  assert.equal(readPlay('debate/plato').round, 2);
  raw.value = '{';
  assert.equal(readPlay('debate/plato'), undefined);
  sessionStorage.setItem = () => { throw new Error('full'); };
  writePlay('debate/plato', {round: 3});
  assert.equal(readPlay('debate/plato'), undefined);
});
