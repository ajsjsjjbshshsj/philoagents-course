import { offerTrialStats, beginVisit, sampleFrame } from '../services/trialEvents.js';
// 哲学小镇 3D 入口：第一人称漫游 + 点击/走近对话。
// 与 Phaser 版并存：index.html 是 2D 版，3d.html 是本入口，后端接口共用。
import * as THREE from 'three';
import { frameBudget, frameFence, initialTier, profiles, ratioFor, renderLoop, softwareRenderer } from './quality.js';
import { createCinema } from './cinema';
import { buildHall } from './hall';
import { PHILOSOPHERS } from './philosophers';
import { dailyBoard } from './dailyBoard.js';
import { mountRoundtable } from './roundtable.js';
import { setPortrait } from '../classes/SocratesPortrait';
import { createBillboard } from './socratesBillboard';
import { buildWorld, DAY, DUSK } from './scene';
import DialogueManager from '../classes/DialogueManager';
import { mountRecoveryPanel } from './recoveryPanel';
import { syncLoggedInProgress } from '../services/auth.js';

const $ = (id) => document.getElementById(id);
const canvas = $('scene');

const quality = $('quality');
const requested = new URLSearchParams(location.search).get('quality');
quality.value = Object.hasOwn(profiles, requested) ? requested : 'auto';
// Post-processing already uses multisampled targets. Avoid a second full-size MSAA buffer.
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false });
const software = softwareRenderer(renderer.getContext());
let tier = initialTier(innerWidth, navigator, quality.value, software);
const budget = frameBudget();
const fence = software ? frameFence(renderer.getContext()) : null;
let requestedTier = null;
function shadows() {
  return software ? tier === 'high' : tier !== 'low';
}
function activeProfile() {
  // Preserve high-quality grading on software WebGL, use a single pass for
  // standard and below. Resolution still differs between all four tiers.
  return software ? { ...profiles[tier], post: tier === 'high', software } : profiles[tier];
}
let lost = false;
let drawnFrames = 0;
renderer.shadowMap.enabled = shadows();
renderer.shadowMap.autoUpdate = false;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = .95;

const scene = new THREE.Scene();
scene.background = DAY.sky.clone();
scene.fog = new THREE.Fog(DAY.fog.clone(), 7, 61);

const camera = new THREE.PerspectiveCamera(54, 1, 0.1, 400);

const hemi = new THREE.HemisphereLight(DAY.hemiSky, DAY.hemiGround, DAY.hemiIntensity);
scene.add(hemi);
const sun = new THREE.DirectionalLight(DAY.sunColor, DAY.sunIntensity);
sun.position.copy(DAY.sunPos);
sun.castShadow = true;
const shadowSize = software ? 1024 : 2048;
sun.shadow.mapSize.set(shadowSize, shadowSize);
sun.shadow.camera.left = -48;
sun.shadow.camera.right = 48;
sun.shadow.camera.top = 48;
sun.shadow.camera.bottom = -48;
sun.shadow.camera.far = 140;
sun.shadow.bias = -0.00024;
sun.shadow.normalBias = .026;
scene.add(sun);
scene.add(sun.target);

const world = buildWorld(scene);
const hall = buildHall(scene, world.colliders, canvas.dataset.hallModel, renderer);
let cinema = createCinema(renderer, scene, camera, activeProfile());

const figures = new Map();
PHILOSOPHERS.forEach((p) => {
  const fig = createBillboard(p, hall.stone);
  scene.add(fig.group);
  figures.set(p.id, { data: p, ...fig });
});

// ---------- 玩家状态 ----------
const player = {
  pos: new THREE.Vector3(0, 1.7, 22.6),
  yaw: 0,
  pitch: 0.055,
};
let overview = false;
let dusk = false;
let started = false;
let autoWalk = null; // { target: Vector3, philosopherId }
const keys = new Set();
const joy = { x: 0, y: 0, active: false };

let resizePending = false;
function resize() {
  if (lost) return;
  // The mobile keyboard can resize the viewport repeatedly during a turn.
  if (document.body.classList.contains('talking') || document.hidden) {
    resizePending = true;
    return;
  }
  resizePending = false;
  renderer.setPixelRatio(ratioFor(tier, innerWidth, innerHeight, window.devicePixelRatio, software));
  canvas.dataset.quality = tier;
  budget.reset();
  renderer.setSize(window.innerWidth, window.innerHeight);
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  cinema.resize();
}
function setTier(value) {
  if (value !== tier) {
    tier = value;
    renderer.shadowMap.enabled = shadows();
    renderer.shadowMap.needsUpdate = true;
    const profile = activeProfile();
    if (cinema.settings.enabled || profile.post) {
      cinema.dispose();
      cinema = createCinema(renderer, scene, camera, profile);
    }
  }
  resize();
}
quality.onchange = () => {
  // Coalesce selection changes and release old resources only once the
  // previous draw has finished. Keep the native select handler inexpensive.
  requestedTier = initialTier(innerWidth, navigator, quality.value, software);
  canvas.focus({ preventScroll: true });
};
window.addEventListener('resize', resize);
window.addEventListener('orientationchange', () => setTimeout(resize, 120));
resize();

const isTouch = 'ontouchstart' in window || Boolean(window.matchMedia?.('(pointer: coarse)').matches);
if (isTouch) document.body.classList.add('touch');

const rotateTip = $('rotate-tip');
if (rotateTip) {
  try {
    if (sessionStorage.getItem('philo-hide-rotate-tip') === '1') rotateTip.classList.add('dismissed');
  } catch { /* ignore storage errors */ }
  $('rotate-tip-close')?.addEventListener('click', () => {
    rotateTip.classList.add('dismissed');
    try { sessionStorage.setItem('philo-hide-rotate-tip', '1'); } catch { /* ignore storage errors */ }
  });
}

const socrates = figures.get('socrates');
world.drawBoard('哲学小镇', ['选择一位哲学家', isTouch ? '走近后轻点交谈' : '走近后按空格交谈']);

// ---------- 对话面板 ----------
let active = null;
let lastVisitor = null;
const dialogue = new DialogueManager({
  philosophers: PHILOSOPHERS,
}, {
  inlineHistory: true,
  onEmotion(emotion) { if (active) figures.get(active.id).change(emotion); },
  onClose() {
    if (active) {
      figures.get(active.id).group.visible = true;
      frameVisitor(active);
      lastVisitor = active;
    }
    active = null;
    document.body.classList.remove('talking');
    syncRendering();
    canvas.focus({ preventScroll: true });
  },
});
dialogue.initialize();

function openDialogue(p, topic) {
  if (!p || active) return;
  active = p;
  // Keep one visible face. The plane still tracks the emotion behind the portrait.
  const figure = figures.get(p.id);
  figure.preload();
  figure.group.visible = false;
  autoWalk = null;
  keys.clear();
  if (dragging && canvas.hasPointerCapture(dragging.id)) canvas.releasePointerCapture(dragging.id);
  if (joy.active && joystick.hasPointerCapture(joy.id)) joystick.releasePointerCapture(joy.id);
  if (document.pointerLockElement) document.exitPointerLock();
  syncRendering();
  document.body.classList.add('talking');
  dialogue.startDialogue(p, topic);
}

$('approach').addEventListener('click', () => goTalk(socrates.data));

const accountReady = syncLoggedInProgress().catch(() => null);

const recoveryPanel = mountRecoveryPanel();
$('recovery-open').onclick = () => {
  if (active) return;
  recoveryPanel.open();
  syncRendering();
};
$('recovery-start')?.addEventListener('click', () => recoveryPanel.open());
recoveryPanel.dialog.addEventListener('close', () => {
  syncRendering();
  if (!active) canvas.focus({ preventScroll: true });
});

const directory = $('directory');
const daily = $('daily');
const roundtable = $('roundtable');
const prepareRoundtable = mountRoundtable(roundtable);
const browsing = () => directory.open || daily.open || roundtable.open || recoveryPanel.isOpen;
const board = dailyBoard(daily, id => dialogue.hasUnfinishedTurn(id) || dialogue.debate.ongoing(id), goTalk);
dialogue.onDailySaved = board.record;
function browse(panel) {
  if (active) return;
  autoWalk = null;
  if (panel === daily) board.prepare();
  panel.showModal();
  panel.scrollTop = 0;
  syncRendering();
}
$('choose').onclick = () => browse(directory);
$('daily-open').onclick = () => browse(daily);
$('roundtable-open').onclick = () => {
  if (active) return;
  browse(roundtable);
  prepareRoundtable();
};
$('daily-close').onclick = () => daily.close();
$('directory-close').onclick = () => directory.close();
roundtable.onclose = daily.onclose = directory.onclose = () => {
  syncRendering();
  if (!active) canvas.focus({ preventScroll: true });
};
for (const person of PHILOSOPHERS) {
  const button = document.createElement('button');
  button.dataset.person = person.id;
  const image = new Image();
  image.alt = '';
  image.onerror = () => {
    image.onerror = () => { image.hidden = true; };
    setPortrait(image, 'questioning', person.id);
  };
  setPortrait(image, 'calm', person.id);
  const title = document.createElement('span');
  title.textContent = person.zh;
  button.append(image, title);
  button.onclick = () => {
    directory.close();
    goTalk(person);
  };
  $('visitors').append(button);
}

function goTalk(p, topic) {
  if (active) return;
  if (!started) startRoam();
  if (lost) return openDialogue(p, topic);
  if (overview) toggleOverview(false);
  const target = new THREE.Vector3(p.pos[0], 1.7, p.pos[1]);
  if (player.pos.distanceTo(target) <= 2.1) {
    openDialogue(p, topic);
    return;
  }
  const waypoints = routeTo(target);
  if (waypoints.length) {
    figures.get(p.id).preload();
    autoWalk = { waypoints, philosopher: p, topic };
  } else if (topic) {
    openDialogue(p, topic);
  }
}

// Search only on click. Use the same collision checks as walking, including the
// hall's entrance. Stop on the accessible side of the portrait.
function routeTo(target) {
  const start = player.pos.clone();
  const queue = [start];
  const parent = new Map([[start, null]]);
  const visited = new Set();
  const clear = (a, b) => {
    const steps = Math.ceil(a.distanceTo(b) / .25);
    const point = new THREE.Vector3();
    for (let i = 1; i <= steps; i++) {
      if (!canStand(point.lerpVectors(a, b, i / steps))) return false;
    }
    return true;
  };
  for (let i = 0; i < queue.length; i++) {
    const point = queue[i];
    const dest = point.clone().sub(target).setLength(1.8).add(target);
    if (clear(point, dest)) {
      const path = [dest];
      let next = point;
      while (parent.get(next)) {
        const prev = parent.get(next);
        if (!clear(prev, path[0])) path.unshift(next);
        next = prev;
      }
      return path;
    }
    for (const [x, z] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const next = point.clone();
      next.x += x * .5;
      next.z += z * .5;
      const id = Math.round(next.x * 2) * 256 + Math.round(next.z * 2);
      if (visited.has(id)) continue;
      visited.add(id);
      if (canStand(next)) {
        queue.push(next);
        parent.set(next, point);
      }
    }
  }
  return [];
}

// Back out along a clear line without crossing another portrait or a column.
// Prefer the original approach angle. Try both sides if a pillar blocks it.
function frameVisitor(person) {
  const center = new THREE.Vector3(person.pos[0], player.pos.y, person.pos[1]);
  const offset = player.pos.clone().sub(center);
  if (offset.length() >= 3.15) return;
  const axis = new THREE.Vector3(0, 1, 0);
  const probe = new THREE.Vector3();
  const start = player.pos.clone();
  let best = offset.length();
  for (const angle of [0, .4, -.4, .8, -.8, 1.2, -1.2]) {
    const end = offset.clone().setLength(3.15).applyAxisAngle(axis, angle).add(center);
    const steps = Math.ceil(start.distanceTo(end) / .1);
    for (let i = 1; i <= steps; i++) {
      const point = probe.lerpVectors(start, end, i / steps);
      if (!canStand(point)) break;
      if (point.distanceTo(center) > best) {
        player.pos.copy(point);
        best = point.distanceTo(center);
      }
    }
    if (best >= 3.14) break;
  }
  faceToward(center);
  player.pitch = -.08;
}

const collisionProbe = new THREE.Vector3();
function canStand(point) {
  collide(collisionProbe.copy(point));
  return collisionProbe.distanceToSquared(point) < .00001;
}

function faceToward(point) {
  const dx = point.x - player.pos.x;
  const dz = point.z - player.pos.z;
  player.yaw = Math.atan2(dx, -dz);
  player.pitch = -0.03;
}

// ---------- 输入：键盘 / 拖动环视 / 点击人物 / 摇杆 ----------
window.addEventListener('keydown', (e) => {
  if (browsing()) return;
  if (active) {
    if (e.key === 'Escape') dialogue.closeDialogue();
    return;
  }
  if (!started || e.target.closest?.('input,select')) return;
  if (e.target.closest?.('button,a') && e.code === 'Space') return;
  keys.add(e.key.toLowerCase());
  if (!overview && nearest && (e.key.toLowerCase() === 'e' || e.code === 'Space')) {
    e.preventDefault();
    if (!e.repeat) openDialogue(nearest);
  }
});
window.addEventListener('keyup', (e) => keys.delete(e.key.toLowerCase()));

let dragging = null;
canvas.addEventListener('pointerdown', (e) => {
  if (active || dragging) return;
  dragging = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: 0 };
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove', (e) => {
  if (!dragging || e.pointerId !== dragging.id || overview) return;
  const dx = e.clientX - dragging.x;
  const dy = e.clientY - dragging.y;
  dragging.moved += Math.abs(dx) + Math.abs(dy);
  dragging.x = e.clientX;
  dragging.y = e.clientY;
  const yawScale = e.pointerType === 'touch' ? 0.0056 : 0.0042;
  const pitchScale = e.pointerType === 'touch' ? 0.004 : 0.0032;
  player.yaw += dx * yawScale;
  player.pitch = THREE.MathUtils.clamp(player.pitch - dy * pitchScale, -0.9, 0.9);
});
const endDrag = (e) => {
  if (!dragging || e.pointerId !== dragging.id) return false;
  const wasClick = dragging.moved < 7;
  dragging = null;
  return wasClick;
};
canvas.addEventListener('pointerup', (e) => {
  const wasClick = endDrag(e);
  if (!wasClick || !started || overview) return;
  // 点击人物：射线检测
  const ndc = new THREE.Vector2(
    (e.clientX / window.innerWidth) * 2 - 1,
    -(e.clientY / window.innerHeight) * 2 + 1,
  );
  const ray = new THREE.Raycaster();
  ray.setFromCamera(ndc, camera);
  const groups = [...figures.values()].map((f) => f.group);
  const hits = ray.intersectObjects(groups, true);
  if (hits.length) {
    const id = hits[0].object.userData.philosopherId;
    const p = PHILOSOPHERS.find((x) => x.id === id);
    if (p) goTalk(p);
  }
});
canvas.addEventListener('pointercancel', (e) => { endDrag(e); });

const joystick = $('joystick');
const stick = $('stick');
function joyMove(e) {
  const rect = joystick.getBoundingClientRect();
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  let dx = (e.clientX - cx) / (rect.width / 2);
  let dy = (e.clientY - cy) / (rect.height / 2);
  const len = Math.hypot(dx, dy);
  if (len > 1) { dx /= len; dy /= len; }
  joy.x = dx;
  joy.y = dy;
  stick.style.transform = `translate(calc(-50% + ${dx * 32}px), calc(-50% + ${dy * 32}px))`;
}
joystick.addEventListener('pointerdown', (e) => {
  if (active || joy.active) return;
  joy.id = e.pointerId;
  joy.active = true;
  joystick.setPointerCapture(e.pointerId);
  joyMove(e);
});
joystick.addEventListener('pointermove', (e) => {
  if (joy.active && e.pointerId === joy.id) joyMove(e);
});
const joyEnd = (e) => {
  if (e && (!joy.active || e.pointerId !== joy.id)) return;
  joy.active = false;
  joy.id = null;
  joy.x = 0;
  joy.y = 0;
  stick.style.transform = 'translate(-50%,-50%)';
};
joystick.addEventListener('pointerup', joyEnd);
joystick.addEventListener('pointercancel', joyEnd);

// ---------- 俯瞰 / 黄昏 ----------
const envTarget = { ...DAY };
function applyEnv(env) {
  scene.background.copy(env.sky);
  scene.fog.color.copy(env.fog);
  sun.color.copy(env.sunColor);
  sun.intensity = env.sunIntensity;
  sun.position.copy(env.sunPos);
  renderer.shadowMap.needsUpdate = true;
  hemi.color.copy(env.hemiSky);
  hemi.groundColor.copy(env.hemiGround);
  hemi.intensity = env.hemiIntensity;
  world.glassMats.forEach((m) => { m.emissiveIntensity = env.glass; });
  world.stars.material.opacity = env.stars;
  world.flames.forEach((f) => { f.visible = env.flame > 0.5; });
  world.flameLights.forEach((l) => { l.intensity = env.flame; });
}
let envFrom = DAY;
let envTo = DAY;
let envT = 1;
function setDusk(on) {
  dusk = on;
  envFrom = { ...envTarget };
  envTo = on ? DUSK : DAY;
  envT = 0;
  $('btn-dusk').textContent = on ? '日间' : '黄昏';
  $('btn-dusk').classList.toggle('active', on);
}
$('btn-dusk').addEventListener('click', () => setDusk(!dusk));

function toggleOverview(force) {
  overview = force !== undefined ? force : !overview;
  $('btn-overview').textContent = overview ? '回到地面' : '俯瞰';
  $('btn-overview').classList.toggle('active', overview);
}
$('btn-overview').addEventListener('click', () => toggleOverview());

function tryLandscapeFullscreen() {
  if (!isTouch) return;
  const root = document.documentElement;
  if (!document.fullscreenElement && root.requestFullscreen) {
    Promise.resolve(root.requestFullscreen({ navigationUI: 'hide' }))
      .then(() => screen.orientation?.lock?.('landscape'))
      .catch(() => { /* iOS Safari / 微信不支持时静默降级 */ });
  } else if (screen.orientation?.lock) {
    Promise.resolve(screen.orientation.lock('landscape')).catch(() => {});
  }
}

const statsConsent = offerTrialStats($('start-btn'));
async function startRoam() {
  await accountReady;
  if (statsConsent?.checked) beginVisit(isTouch);
  started = true;
  tryLandscapeFullscreen();
  canvas.focus();
  $('start-overlay').style.display = 'none';
}
$('start-btn').addEventListener('click', startRoam);

// ---------- 主循环 ----------
let nearest = null;
let t = 0;
const overviewPos = new THREE.Vector3(0, 46, 46);
const camTarget = new THREE.Vector3();

function collide(pos) {
  const flat = Math.hypot(pos.x, pos.z);
  if (flat > 40) {
    pos.x *= 40 / flat;
    pos.z *= 40 / flat;
  }
  world.colliders.forEach((c) => {
    const dx = pos.x - c.x;
    const dz = pos.z - c.z;
    const d = Math.hypot(dx, dz);
    if (d > 0.001 && d < c.r) {
      pos.x = c.x + (dx / d) * c.r;
      pos.z = c.z + (dz / d) * c.r;
    }
  });
  hall.collide(pos);
  // 哲学家本体碰撞
  figures.forEach((f) => {
    const dx = pos.x - f.group.position.x;
    const dz = pos.z - f.group.position.z;
    const d = Math.hypot(dx, dz);
    if (d > 0.001 && d < 1.05) {
      pos.x = f.group.position.x + (dx / d) * 1.05;
      pos.z = f.group.position.z + (dz / d) * 1.05;
    }
  });
}

function tick(time, dt, walkDt) {
  if (requestedTier) {
    if (requestedTier !== tier) setTier(requestedTier);
    else budget.reset();
    requestedTier = null;
  }
  t += dt;

  // 环境过渡（日间 <-> 黄昏）
  if (envT < 1) {
    envT = Math.min(1, envT + dt / 1.6);
    const k = envT * envT * (3 - 2 * envT);
    const mix = (a, b) => a.clone().lerp(b, k);
    envTarget.sky = mix(envFrom.sky, envTo.sky);
    envTarget.fog = mix(envFrom.fog, envTo.fog);
    envTarget.sunColor = mix(envFrom.sunColor, envTo.sunColor);
    envTarget.hemiSky = mix(envFrom.hemiSky, envTo.hemiSky);
    envTarget.hemiGround = mix(envFrom.hemiGround, envTo.hemiGround);
    envTarget.sunPos = envFrom.sunPos.clone().lerp(envTo.sunPos, k);
    envTarget.sunIntensity = THREE.MathUtils.lerp(envFrom.sunIntensity, envTo.sunIntensity, k);
    envTarget.hemiIntensity = THREE.MathUtils.lerp(envFrom.hemiIntensity, envTo.hemiIntensity, k);
    envTarget.glass = THREE.MathUtils.lerp(envFrom.glass, envTo.glass, k);
    envTarget.stars = THREE.MathUtils.lerp(envFrom.stars, envTo.stars, k);
    envTarget.flame = THREE.MathUtils.lerp(envFrom.flame, envTo.flame, k);
    applyEnv(envTarget);
  }

  // 喷泉水花
  const posAttr = world.fountain.drops.geometry.getAttribute('position');
  for (let i = 0; i < posAttr.count; i += 1) {
    let y = posAttr.getY(i) - world.fountain.speeds[i] * dt * 1.6;
    if (y < 0.85) y = 3.2 + Math.random() * 1.2;
    posAttr.setY(i, y);
  }
  posAttr.needsUpdate = true;
  world.fountain.water.position.y = 0.82 + Math.sin(t * 1.7) * 0.015;
  world.clouds.rotation.y = t * 0.004;
  world.flames.forEach((f, i) => {
    if (f.visible) {
      f.scale.y = 1 + Math.sin(t * 11 + i * 1.7) * 0.22;
      f.rotation.y = t * 2 + i;
    }
  });

  if (started && !overview && !active && !browsing()) {
    const forward = new THREE.Vector3(Math.sin(player.yaw), 0, -Math.cos(player.yaw));
    const right = new THREE.Vector3(Math.cos(player.yaw), 0, Math.sin(player.yaw));
    const move = new THREE.Vector3();
    if (keys.has('w') || keys.has('arrowup')) move.add(forward);
    if (keys.has('s') || keys.has('arrowdown')) move.sub(forward);
    if (keys.has('d') || keys.has('arrowright')) move.add(right);
    if (keys.has('a') || keys.has('arrowleft')) move.sub(right);
    if (joy.active) {
      move.addScaledVector(forward, -joy.y);
      move.addScaledVector(right, joy.x);
    }
    if (move.lengthSq() > 0) {
      autoWalk = null;
      const speed = keys.has('shift') ? 9.5 : 5.6;
      move.normalize().multiplyScalar(speed * dt);
      player.pos.add(move);
    } else if (autoWalk) {
      const dest = autoWalk.waypoints[0];
      const to = dest.clone().sub(player.pos);
      to.y = 0;
      const dist = to.length();
      if (dist < 0.14 && autoWalk.waypoints.length > 1) {
        autoWalk.waypoints.shift();
      } else if (dist < 0.14) {
        const { philosopher: p, topic } = autoWalk;
        autoWalk = null;
        faceToward(new THREE.Vector3(p.pos[0], 1.7, p.pos[1]));
        openDialogue(p, topic);
        return;
      } else {
        // 自动行走时镜头平滑转向行进方向
        const desiredYaw = Math.atan2(to.x, -to.z);
        let diff = desiredYaw - player.yaw;
        while (diff > Math.PI) diff -= Math.PI * 2;
        while (diff < -Math.PI) diff += Math.PI * 2;
        player.yaw += diff * Math.min(1, dt * 3.2);
        player.pos.add(to.normalize().multiplyScalar(Math.min(dist, 6.4 * walkDt)));
      }
    }
    collide(player.pos);
  }

  // 最近哲学家提示
  nearest = null;
  let nearestDist = 2.1;
  if (lastVisitor) {
    const d = Math.hypot(player.pos.x - lastVisitor.pos[0], player.pos.z - lastVisitor.pos[1]);
    if (d < 3.35) nearest = lastVisitor;
    else lastVisitor = null;
  }
  PHILOSOPHERS.forEach((p) => {
    const d = Math.hypot(player.pos.x - p.pos[0], player.pos.z - p.pos[1]);
    if (d < nearestDist) {
      nearestDist = d;
      nearest = p;
    }
  });
  const hint = $('hint');
  document.body.classList.toggle('nearby', !!nearest && !overview);
  if (nearest && started && !overview && (!active || active.id !== nearest.id)) {
    hint.textContent = isTouch ? `轻点 · 与${nearest.zh}交谈` : `空格 · 与${nearest.zh}交谈`;
    hint.style.display = 'block';
    hint.onclick = () => openDialogue(nearest);
  } else {
    hint.style.display = 'none';
  }

  // 相机
  scene.fog.near = overview ? 55 : 4.5;
  scene.fog.far = overview ? 165 : 46;
  if (overview) {
    camera.position.lerp(overviewPos, Math.min(1, dt * 2.4));
    camTarget.lerp(new THREE.Vector3(0, 0, -2), Math.min(1, dt * 2.4));
    camera.lookAt(camTarget);
  } else {
    const bob = (keys.size || joy.active || autoWalk) ? Math.sin(t * 9) * 0.035 : 0;
    camera.position.set(player.pos.x, player.pos.y + bob, player.pos.z);
    const look = new THREE.Vector3(
      Math.sin(player.yaw) * Math.cos(player.pitch),
      Math.sin(player.pitch),
      -Math.cos(player.yaw) * Math.cos(player.pitch),
    );
    camTarget.copy(camera.position).add(look);
    camera.lookAt(camTarget);
  }

  hall.update(t, 1 - (envTarget.glass - DAY.glass) * .9);
  for (const figure of figures.values()) figure.update(player.pos);
  const subject = active || autoWalk?.philosopher || nearest || socrates.data;
  const objective = autoWalk
    ? `正在走向${subject.zh}　·　移动可取消`
    : (isTouch ? '走近任意一位哲学家，轻点交谈' : '走近任意一位哲学家，按空格交谈');
  if ($('objective').textContent !== objective) $('objective').textContent = objective;
  if (overview) renderer.render(scene, camera);
  else cinema.draw(figures.get(subject.id).group.position);
  drawnFrames++;
  const roaming = started && !active && !browsing() && !overview;
  sampleFrame(roaming);
  if (quality.value === 'auto' && started && tier !== 'low') {
    const next = budget.sample(time, tier);
    if (next !== tier) setTier(next);
  } else budget.reset();
  return true;
}
function frameRate() {
  if (requestedTier) return 60;
  if (!started) return software ? 3 : 6;
  if (!software) return profiles[tier].fps;
  const idle = !keys.size && !dragging && !joy.active && !autoWalk && envT === 1 && !overview;
  return idle ? 5 : 24;
}
const loop = renderLoop(tick, frameRate,
  requestAnimationFrame.bind(window), cancelAnimationFrame.bind(window), fence);
function syncRendering() {
  keys.clear();
  joyEnd();
  dragging = null;
  budget.reset();
  // A stopped WebGL loop cannot queue more GPU work behind DOM input.
  const visible = !document.hidden && !lost && !active && !browsing();
  if (visible && resizePending) resize();
  loop.setActive(visible);
}
document.addEventListener('visibilitychange', syncRendering);
canvas.addEventListener('webglcontextlost', event => {
  event.preventDefault();
  lost = true;
  fence?.clear();
  autoWalk = null;
  $('scene-status').hidden = false;
  syncRendering();
});
canvas.addEventListener('webglcontextrestored', () => {
  lost = false;
  $('scene-status').hidden = true;
  cinema.dispose();
  if (quality.value !== 'auto') tier = quality.value;
  renderer.shadowMap.enabled = shadows();
  cinema = createCinema(renderer, scene, camera, activeProfile());
  renderer.shadowMap.needsUpdate = true;
  resize();
  syncRendering();
});
applyEnv(DAY);
syncRendering();

// 供自动化验证读取的最小状态（不含任何敏感信息）
window.__philo3d = {
  get started() { return started; },
  get activeId() { return active ? active.id : null; },
  get direction() { return [player.yaw, player.pitch]; },
  get cinema() { return cinema.settings; },
  get quality() { return tier; },
  get rendering() { return loop.running; },
  get frames() { return drawnFrames; },
  get portrait() { return socrates.status(); },
  portraitOf(id) { return figures.get(id)?.status(); },
  get playerPos() { return [player.pos.x, player.pos.z]; },
  philosophers: PHILOSOPHERS.map((p) => p.id),
  start: startRoam,
  goTalkById(id) {
    const p = PHILOSOPHERS.find((x) => x.id === id);
    if (p) goTalk(p);
  },
};
