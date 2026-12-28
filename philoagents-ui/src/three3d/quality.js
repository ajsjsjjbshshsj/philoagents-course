// Budget the drawing buffer, not CSS pixels. Text and controls stay at native resolution.
export const profiles = {
  high: { fps: 60, ratio: 2, pixels: 3700000, post: true, focus: true },
  standard: { fps: 60, ratio: 1.5, pixels: 2100000, post: true, focus: false },
  mobile: { fps: 30, ratio: 1.25, pixels: 1250000, post: false },
  low: { fps: 30, ratio: 1, pixels: 760000, post: false },
};

export function initialTier(width, device, requested) {
  if (Object.hasOwn(profiles, requested)) return requested;
  const cpu = device.hardwareConcurrency || 4;
  const memory = device.deviceMemory;
  const small = width <= 760 || device.maxTouchPoints > 0 && width < 1050;
  if (cpu <= 2 || memory <= 2 || (small && (cpu <= 4 || memory <= 4))) return 'low';
  if (small || cpu <= 4 || memory <= 4) return 'mobile';
  return cpu >= 8 && memory >= 8 ? 'high' : 'standard';
}

export function ratioFor(tier, width, height, dpr) {
  const profile = profiles[tier];
  return Math.min(dpr || 1, profile.ratio, Math.sqrt(profile.pixels / Math.max(1, width * height)));
}

// Only downgrade in automatic mode. Two sustained slow windows avoid oscillation.
export function frameBudget() {
  let start, last, frames, slow;
  function reset() {
    start = last = undefined;
    frames = slow = 0;
  }
  reset();
  return {
    reset,
    sample(now, tier) {
      if (last !== undefined && (now - last >= 1000 || now < last)) reset();
      last = now;
      if (start === undefined) start = now;
      else frames++;
      if (now - start < 5000) return tier;
      slow = now - start > frames * 1350 / profiles[tier].fps ? slow + 1 : 0;
      start = now;
      frames = 0;
      if (slow < 2) return tier;
      reset();
      return { high: 'standard', standard: 'mobile', mobile: 'low', low: 'low' }[tier];
    },
  };
}

export function renderLoop(draw, frameRate, request, cancel) {
  let handle, next, last, interval;
  function step(time) {
    handle = request(step);
    const ms = 1000 / frameRate();
    if (ms !== interval || time - last > 1000) next = time;
    interval = ms;
    if (time + 0.5 < next) return;
    // Advance deadlines without accumulating rounding error at e.g. 90 Hz.
    next += (1 + Math.floor((time + 0.5 - next) / ms)) * ms;
    const dt = last === undefined ? 0 : Math.min(0.05, (time - last) / 1000);
    last = time;
    draw(time, dt);
  }
  return {
    setActive(active) {
      if (!active && handle !== undefined) {
        cancel(handle);
        handle = last = interval = undefined;
      } else if (active && handle === undefined) {
        handle = request(step);
      }
    },
    get running() { return handle !== undefined; },
  };
}
