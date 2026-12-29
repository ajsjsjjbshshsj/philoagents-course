import test from 'node:test';
import assert from 'node:assert/strict';
import { watchDialogueViewport } from './dialogueViewport.js';

function fixture() {
  const host = Object.assign(new EventTarget(), { innerHeight: 844 });
  const viewport = host.visualViewport = Object.assign(new EventTarget(), {
    height: 844, offsetTop: 0, scale: 1,
  });
  const props = new Map(), names = new Set();
  const root = {
    style: { setProperty: (k, v) => props.set(k, v), removeProperty: k => props.delete(k) },
    classList: {
      add: name => names.add(name),
      toggle: (name, enabled) => enabled ? names.add(name) : names.delete(name),
      remove: (...items) => items.forEach(item => names.delete(item)),
    },
  };
  return { root, host, viewport, props, names };
}

test('keyboard resize, viewport pan, rotation and cleanup', () => {
  const { root, host, viewport, props, names } = fixture();
  const stop = watchDialogueViewport(root, host);
  assert.equal(names.size, 0);
  viewport.height = 470.6;
  viewport.dispatchEvent(new Event('resize'));
  assert.equal(props.get('--visible-height'), '470px');
  viewport.offsetTop = 91;
  viewport.dispatchEvent(new Event('scroll'));
  assert.equal(props.get('--visible-top'), '91px');
  host.innerHeight = 390;
  viewport.height = 165;
  host.dispatchEvent(new Event('resize'));
  assert(names.has('keyboard-compact'));
  viewport.height = 390;
  viewport.dispatchEvent(new Event('resize'));
  assert.equal(names.size, 0);
  stop();
  viewport.height = 140;
  viewport.dispatchEvent(new Event('resize'));
  assert.equal(props.size, 0);
});

test('zoom and browsers without visualViewport keep the normal layout', () => {
  const { root, host, viewport, names } = fixture();
  viewport.height = 300;
  viewport.scale = 2;
  watchDialogueViewport(root, host)();
  watchDialogueViewport(root, {})();
  assert.equal(names.size, 0);
});
