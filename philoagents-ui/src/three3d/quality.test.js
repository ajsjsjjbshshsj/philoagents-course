import test from 'node:test';
import assert from 'node:assert/strict';
import { frameBudget, initialTier, ratioFor, renderLoop } from './quality.js';

test('device defaults and manual override', () => {
  const fast = { hardwareConcurrency: 8, deviceMemory: 8 };
  assert.equal(initialTier(1440, fast), 'high');
  assert.equal(initialTier(1440, { hardwareConcurrency: 6 }), 'standard');
  assert.equal(initialTier(390, fast), 'mobile');
  assert.equal(initialTier(390, {}), 'low');
  assert.equal(initialTier(1440, fast, 'low'), 'low');
  assert.equal(initialTier(320, {}, 'high'), 'high');
  assert.equal(initialTier(390, fast, 'constructor'), 'mobile');
  assert.ok(ratioFor('low', 1920, 1080, 2) ** 2 * 1920 * 1080 <= 760001);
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
