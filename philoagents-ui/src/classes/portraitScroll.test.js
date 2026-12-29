import assert from 'node:assert/strict';
import test from 'node:test';
import SocratesPortrait from './SocratesPortrait.js';

test('a new question starts at the top and partial replies respect manual scrolling', () => {
  const lines = { scrollTop: 42, scrollHeight: 900 };
  const view = {
    entry: { querySelector: () => null }, syncInscribe() {},
    player: { textContent: '前一轮' }, sage: { parentElement: lines },
  };
  const show = (q, a) => SocratesPortrait.prototype.display.call(view, q, a);
  show('下一轮', '长回答'.repeat(100));
  assert.equal(lines.scrollTop, 0);
  lines.scrollTop = 56;
  show('下一轮', '长回答'.repeat(200));
  assert.equal(lines.scrollTop, 56);
  show('下一轮', '');
  assert.equal(lines.scrollTop, 0);
});
