// Budget the drawing buffer, not CSS pixels. Text and controls stay at native resolution.
export const profiles = {
  high: { fps: 60, ratio: 2, pixels: 3700000, post: true, focus: true },
  standard: { fps: 60, ratio: 1.5, pixels: 2100000, post: true, focus: false },
  mobile: { fps: 30, ratio: 1.25, pixels: 1250000, post: false },
  low: { fps: 30, ratio: 1, pixels: 520000, post: false },
};

// Only use this signal locally. A VM can report a large CPU count without a GPU.
export function softwareRenderer(gl) {
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  return !!info && /swiftshader|llvmpipe|softpipe|software|basic render driver|lavapipe/i
    .test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
}

export function initialTier(width, device, requested, software = false) {
  if (Object.hasOwn(profiles, requested)) return requested;
  if (software || device.connection?.saveData) return 'low';
  const cpu = device.hardwareConcurrency || 4;
  const memory = device.deviceMemory;
  const small = width <= 760 || device.maxTouchPoints > 0 && width < 1050;
  if (cpu <= 2 || memory <= 2 || (small && (cpu <= 4 || memory <= 4))) return 'low';
  if (small || cpu < 8 || memory <= 4) return 'mobile';
  return 'standard';
}

export function ratioFor(tier, width, height, dpr, software = false) {
  const profile = profiles[tier];
  const pixels = software ? { high: 760000, standard: 600000, mobile: 430000, low: 300000 }[tier] : profile.pixels;
  return Math.min(dpr || 1, profile.ratio, Math.sqrt(pixels / Math.max(1, width * height)));
}

// Only downgrade in automatic mode. Two sustained slow windows avoid oscillation.
export function frameBudget() {
  let start, last, frames, slow, stalls;
  function lower(tier) {
    reset();
    return { high: 'standard', standard: 'mobile', mobile: 'low', low: 'low' }[tier];
  }
  function reset() {
    start = last = undefined;
    frames = slow = stalls = 0;
  }
  reset();
  return {
    reset,
    sample(now, tier) {
      const gap = now - last;
      // Ignore an isolated suspension, but do not discard every frame of a
      // very slow renderer. Visibility and modal transitions reset explicitly.
      stalls = gap >= 120 ? stalls + 1 : 0;
      if (stalls >= 3) return lower(tier);
      if (gap >= 1000 || gap < 0) {
        start = undefined;
        slow = frames = 0;
      }
      last = now;
      if (start === undefined) start = now;
      else frames++;
      if (now - start < 5000) return tier;
      slow = now - start > frames * 1350 / profiles[tier].fps ? slow + 1 : 0;
      start = now;
      frames = 0;
      return slow < 2 ? tier : lower(tier);
    },
  };
}

// Software WebGL can queue many expensive frames before the browser can
// service an input event. Permit only one outstanding draw, never wait on it.
export function frameFence(gl) {
  let pending = null;
  function clear() {
    if (pending) gl.deleteSync(pending);
    pending = null;
  }
  return {
    ready() {
      if (!pending) return true;
      if (gl.clientWaitSync(pending, 0, 0) === gl.TIMEOUT_EXPIRED) return false;
      clear();
      return true;
    },
    submitted() {
      pending = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
      gl.flush();
    },
    clear,
  };
}

export function renderLoop(draw, frameRate, request, cancel, fence) {
  let handle, next, last, interval;
  function step(time) {
    handle = request(step);
    const ms = 1000 / frameRate();
    if (ms !== interval || time - last > 1000) next = time;
    interval = ms;
    if (time + 0.5 < next || (fence && !fence.ready())) return;
    // Advance deadlines without accumulating rounding error at e.g. 90 Hz.
    next += (1 + Math.floor((time + 0.5 - next) / ms)) * ms;
    const dt = last === undefined ? 0 : (time - last) / 1000;
    last = time;
    if (draw(time, Math.min(.05, dt), Math.min(.2, dt))) fence?.submitted();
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
