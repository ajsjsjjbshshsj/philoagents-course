import test from 'node:test';
import assert from 'node:assert/strict';
import { frameBudget, frameFence, initialTier, ratioFor, renderLoop, softwareRenderer } from './quality.js';

test('device defaults and manual override', () => {
  const fast = { hardwareConcurrency: 8, deviceMemory: 8 };
  assert.equal(initialTier(1440, fast), 'standard');
  assert.equal(initialTier(1440, { hardwareConcurrency: 6 }), 'mobile');
  assert.equal(initialTier(1440, fast, 'auto', true), 'low');
  assert.equal(initialTier(1440, fast, 'high', true), 'high');
  assert.equal(softwareRenderer({getExtension: () => null}), false);
  assert.equal(softwareRenderer({getExtension: () => ({}), getParameter: () => 'ANGLE (SwiftShader Device)'}), true);
  assert.ok(ratioFor('low', 1920, 1080, 2, true) ** 2 * 1920 * 1080 <= 300001);
  assert.equal(initialTier(390, fast), 'mobile');
  assert.equal(initialTier(390, {}), 'low');
  assert.equal(initialTier(1440, fast, 'low'), 'low');
  assert.equal(initialTier(320, {}, 'high'), 'high');
  assert.equal(initialTier(390, fast, 'constructor'), 'mobile');
  assert.ok(ratioFor('low', 1920, 1080, 2) ** 2 * 1920 * 1080 <= 760001);
});

test('software rendering only queues one frame and clears stale fences on context loss', () => {
  const deleted = [];
  let result = 'busy', submitted = 0;
  const gate = frameFence({
    TIMEOUT_EXPIRED: 'busy', SYNC_GPU_COMMANDS_COMPLETE: 1,
    fenceSync: () => ++submitted, flush() {},
    deleteSync: value => deleted.push(value),
    clientWaitSync(value, flags, wait) {
      assert.equal(wait, 0);
      return result;
    },
  });
  assert(gate.ready());
  gate.submitted();
  assert(!gate.ready());
  assert(!gate.ready());
  assert.deepEqual(deleted, []);
  result = 'complete';
  assert(gate.ready());
  gate.submitted();
  gate.clear();
  assert(gate.ready());
  assert.deepEqual(deleted, [1, 2]);
});

test('repeated stalls rapidly lower auto quality, even at less than one frame per second', () => {
  const budget = frameBudget();
  let tier = 'standard';
  for (const t of [0, 1400, 2800]) tier = budget.sample(t, tier);
  assert.equal(tier, 'standard');
  assert.equal(budget.sample(4200, tier), 'mobile');
  for (const t of [4350, 4500, 4650]) assert.equal(budget.sample(t, 'mobile'), 'mobile');
  assert.equal(budget.sample(4800, 'mobile'), 'low');
});

test('two slow windows required, suspension resets the sample', () => {
  const budget = frameBudget();
  let tier = 'high';
  for (let i = 0; i <= 100; i++) tier = budget.sample(i * 50, tier);
  assert.equal(tier, 'high');
  for (let i = 0; i <= 100; i++) tier = budget.sample(15000 + i * 50, tier);
  assert.equal(tier, 'high');
  for (let i = 101; i <= 200; i++) tier = budget.sample(15000 + i * 50, tier);
  assert.equal(tier, 'standard');
  for (let i = 0; i < 800; i++) tier = budget.sample(25001 + i * 17, tier);
  assert.equal(tier, 'standard');
});

test('pause cancels draws, resume schedules exactly one loop and resets movement', () => {
  const jobs = new Map(), steps = [];
  let id = 0;
  const loop = renderLoop((_, dt) => steps.push(dt), () => 30,
    fn => { jobs.set(++id, fn); return id; }, key => jobs.delete(key));
  function refresh(time) {
    const tasks = [...jobs.values()];
    jobs.clear();
    tasks.forEach(draw => draw(time));
  }
  loop.setActive(true);
  for (let i = 0; i < 90; i++) refresh(i * 1000 / 90);
  assert.equal(steps.length, 30);
  loop.setActive(false);
  refresh(2000);
  assert.equal(steps.length, 30);
  assert.equal(jobs.size, 0);
  loop.setActive(true);
  loop.setActive(true);
  assert.equal(jobs.size, 1);
  refresh(32000);
  assert.equal(steps.at(-1), 0);
});
