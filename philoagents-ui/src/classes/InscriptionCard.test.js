import test from 'node:test';
import assert from 'node:assert/strict';
import { wrapText } from './InscriptionCard.js';

const measure = line => Array.from(line).length;

test('wraps Chinese, newlines and surrogate pairs', () => {
  assert.deepEqual(wrapText('一二三四\n五🌤六', measure, 3, 4), ['一二三', '四', '五🌤六']);
});

test('keeps Chinese punctuation on the same line as its preceding character', () => {
  assert.deepEqual(wrapText('我不同意。下一句', measure, 4, 4), ['我不同', '意。下一', '句']);
  assert.deepEqual(wrapText('想清楚了？」', measure, 5, 3), ['想清楚', '了？」']);
});

test('limits long quotes with an explicit ellipsis', () => {
  assert.deepEqual(wrapText('考研'.repeat(500), measure, 4, 2), ['考研考研', '考研考…']);
  assert.deepEqual(wrapText('一二三四', measure, 4, 1), ['一二三四']);
});
