// 哲学小镇 3D 入口：第一人称漫游 + 点击/走近对话。
// 与 Phaser 版并存：index.html 是 2D 版，3d.html 是本入口，后端接口共用。
import * as THREE from 'three';
import { PHILOSOPHERS, demoReply } from './philosophers';
import { buildWorld, buildPhilosopherFigure, DAY, DUSK } from './scene';
import { sendChat, loadHistory, BackendUnavailable } from './chatClient';

const $ = (id) => document.getElementById(id);
const canvas = $('scene');

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
scene.background = DAY.sky.clone();
scene.fog = new THREE.Fog(DAY.fog.clone(), 55, 165);

const camera = new THREE.PerspectiveCamera(62, 1, 0.1, 400);

const hemi = new THREE.HemisphereLight(DAY.hemiSky, DAY.hemiGround, DAY.hemiIntensity);
scene.add(hemi);
const sun = new THREE.DirectionalLight(DAY.sunColor, DAY.sunIntensity);
sun.position.copy(DAY.sunPos);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
sun.shadow.camera.left = -48;
sun.shadow.camera.right = 48;
sun.shadow.camera.top = 48;
sun.shadow.camera.bottom = -48;
sun.shadow.camera.far = 140;
sun.shadow.bias = -0.0004;
scene.add(sun);
scene.add(sun.target);

const world = buildWorld(scene);

const figures = new Map();
PHILOSOPHERS.forEach((p) => {
  const fig = buildPhilosopherFigure(p);
  scene.add(fig.group);
  figures.set(p.id, { data: p, ...fig, baseY: 0, phase: Math.random() * Math.PI * 2 });
});

// ---------- 玩家状态 ----------
const player = {
  pos: new THREE.Vector3(0, 1.7, 24),
  yaw: Math.PI, // 面向广场中心（-z 方向为 yaw=0 时的朝向取反，见下方 forward 计算）
  pitch: -0.04,
};
player.yaw = 0; // forward = (sin(yaw), 0, -cos(yaw))，yaw=0 朝 -z，即从南门看向喷泉
let overview = false;
let dusk = false;
let started = false;
let autoWalk = null; // { target: Vector3, philosopherId }
const keys = new Set();
const joy = { x: 0, y: 0, active: false };

function resize() {
  renderer.setSize(window.innerWidth, window.innerHeight);
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

if ('ontouchstart' in window) document.body.classList.add('touch');

// ---------- 本地存档：关系值 / 已交谈 / 共享记忆 ----------
const SAVE_KEY = 'philoagents_3d_save';
function loadSave() {
  try {
    return JSON.parse(localStorage.getItem(SAVE_KEY)) || {};
  } catch (error) {
    return {};
  }
}
const save = loadSave();
save.relation = save.relation || {};
save.talked = save.talked || [];
save.lastTopic = save.lastTopic || null;
function persist() {
  localStorage.setItem(SAVE_KEY, JSON.stringify(save));
}

function objectiveText() {
  const n = save.talked.length;
  if (n < 3) return `目标：与三位哲学家交谈（${n} / 3）`;
  if (n < 6) return `目标：认识更多哲学家（${n} / 6）——告示牌已更新`;
  if (n < PHILOSOPHERS.length) return `目标：与全部十位哲学家交谈（${n} / ${PHILOSOPHERS.length}）`;
  return '目标完成：你已与全部哲学家交谈，广场为你亮灯';
}

function refreshObjective() {
  $('objective').textContent = objectiveText();
  const n = save.talked.length;
  if (n < 3) world.drawBoard('哲学小镇', ['与三位哲学家交谈', `进度 ${n} / 3`]);
  else if (n < 6) world.drawBoard('小镇告示', ['已有旅人开启对话', `继续结识 ${n} / 6`]);
  else if (n < PHILOSOPHERS.length) world.drawBoard('小镇告示', ['思想正在广场流动', `已结识 ${n} / 10`]);
  else world.drawBoard('小镇告示', ['十位哲学家都认识你了', '今夜彩窗为你而亮']);
  document.querySelectorAll('.chip').forEach((chip) => {
    const id = chip.dataset.id;
    const dot = chip.querySelector('.dot');
    if (dot) dot.textContent = save.talked.includes(id) ? '●' : '';
  });
}

// ---------- 对话面板 ----------
let active = null; // 当前对话的 philosopher data
let sending = false;
const historyLoaded = new Set();
const localThreads = new Map(); // id -> [{role, text}]，本页会话内保留

function threadOf(id) {
  if (!localThreads.has(id)) localThreads.set(id, []);
  return localThreads.get(id);
}

function addMessage(role, text) {
  const box = $('dlg-messages');
  const div = document.createElement('div');
  div.className = `msg ${role}`;
  div.textContent = text;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  return div;
}

function renderThread(p) {
  const box = $('dlg-messages');
  box.innerHTML = '';
  const thread = threadOf(p.id);
  if (!thread.length) {
    let greeting = p.greeting;
    // 共享记忆：聊过别人时， greeting 里带一句
    if (save.lastTopic && save.lastTopic.id !== p.id) {
      const other = PHILOSOPHERS.find((x) => x.id === save.lastTopic.id);
      if (other) {
        greeting += `\n（听说你刚和${other.zh}聊过「${save.lastTopic.text}」，我也想听听你的看法。）`;
      }
    }
    addMessage('npc', greeting);
    thread.push({ role: 'npc', text: greeting });
    return;
  }
  thread.forEach((m) => addMessage(m.role, m.text));
}

function relationText(id) {
  const v = save.relation[id] || 0;
  const hearts = '♥'.repeat(Math.min(5, Math.ceil(v / 2))) || '·';
  return `关系 ${v}/10\n${hearts}`;
}

async function openDialogue(p) {
  active = p;
  $('dialogue').classList.add('open');
  $('dlg-name').textContent = p.zh;
  $('dlg-sub').textContent = `${p.name} · ${p.title}`;
  $('dlg-avatar').textContent = p.zh[0];
  $('dlg-relation').innerText = relationText(p.id);
  document.querySelectorAll('.chip').forEach((chip) => {
    chip.classList.toggle('active', chip.dataset.id === p.id);
  });
  const prompts = $('dlg-prompts');
  prompts.innerHTML = '';
  p.prompts.forEach((text) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'prompt-chip';
    btn.textContent = text;
    btn.addEventListener('click', () => submitMessage(text));
    prompts.appendChild(btn);
  });
  renderThread(p);
  $('dlg-input').focus({ preventScroll: true });

  if (!historyLoaded.has(p.id)) {
    historyLoaded.add(p.id);
    const turns = await loadHistory(p.id);
    if (turns && turns.length && active && active.id === p.id) {
      const thread = threadOf(p.id);
      // 只有本地还没有真实问答时才灌历史，避免和刚发的消息重复
      if (!thread.some((m) => m.role === 'me')) {
        thread.length = 0;
        turns.slice(-12).forEach((t) => {
          thread.push({ role: 'me', text: t.user_message });
          thread.push({ role: 'npc', text: t.assistant_message });
        });
        renderThread(p);
        addMessage('sys', '— 以上是你们之前的对话，继续聊吧 —');
      }
    }
  }
}

function closeDialogue() {
  active = null;
  $('dialogue').classList.remove('open');
  document.querySelectorAll('.chip').forEach((chip) => chip.classList.remove('active'));
}

let demoMode = false;
function setDemoMode(on) {
  demoMode = on;
  $('mode-badge').style.display = on ? 'block' : 'none';
}

async function submitMessage(raw) {
  const text = String(raw || '').trim();
  if (!text || !active || sending) return;
  const p = active;
  sending = true;
  $('dlg-send').disabled = true;
  $('dlg-input').value = '';
  threadOf(p.id).push({ role: 'me', text });
  addMessage('me', text);
  const bubble = addMessage('npc', '……');
  try {
    let reply;
    if (demoMode) {
      await new Promise((r) => setTimeout(r, 650));
      reply = demoReply(p, text);
    } else {
      const result = await sendChat(p, text, (partial) => {
        bubble.textContent = partial;
        $('dlg-messages').scrollTop = $('dlg-messages').scrollHeight;
      });
      reply = result.text;
    }
    bubble.textContent = reply;
    threadOf(p.id).push({ role: 'npc', text: reply });
  } catch (error) {
    if (error instanceof BackendUnavailable || error) {
      setDemoMode(true);
      const reply = demoReply(p, text);
      bubble.textContent = reply;
      threadOf(p.id).push({ role: 'npc', text: reply });
      addMessage('sys', '后端未连接，已切换演示模式（本地模拟回复）');
    }
  } finally {
    sending = false;
    $('dlg-send').disabled = false;
    // 关系值与目标进度
    save.relation[p.id] = Math.min(10, (save.relation[p.id] || 0) + 1);
    if (!save.talked.includes(p.id)) save.talked.push(p.id);
    save.lastTopic = { id: p.id, text: text.slice(0, 18) };
    persist();
    refreshObjective();
    if (active && active.id === p.id) $('dlg-relation').innerText = relationText(p.id);
    $('dlg-messages').scrollTop = $('dlg-messages').scrollHeight;
  }
}

$('dlg-form').addEventListener('submit', (e) => {
  e.preventDefault();
  submitMessage($('dlg-input').value);
});
$('dlg-close').addEventListener('click', closeDialogue);

// ---------- 底部名字条 ----------
const chipsEl = $('chips');
PHILOSOPHERS.forEach((p) => {
  const chip = document.createElement('button');
  chip.type = 'button';
  chip.className = 'chip';
  chip.dataset.id = p.id;
  chip.innerHTML = `${p.zh}<span class="dot"></span>`;
  chip.addEventListener('click', () => goTalk(p));
  chipsEl.appendChild(chip);
});
refreshObjective();

function goTalk(p) {
  if (!started) startRoam();
  if (overview) toggleOverview(false);
  const target = new THREE.Vector3(p.pos[0], 1.7, p.pos[1]);
  const toPlayer = player.pos.clone().sub(target);
  toPlayer.y = 0;
  if (toPlayer.lengthSq() < 0.01) toPlayer.set(0, 0, 1);
  toPlayer.normalize().multiplyScalar(3.1);
  const dest = target.clone().add(toPlayer);
  const dist = player.pos.distanceTo(dest);
  if (dist < 1.2) {
    faceToward(target);
    openDialogue(p);
    return;
  }
  // 直线穿过喷泉时绕行：从喷泉一侧的航点过去，避免被碰撞推出去卡死
  const waypoints = [];
  const seg = dest.clone().sub(player.pos);
  const segLenSq = seg.x * seg.x + seg.z * seg.z;
  const tClosest = THREE.MathUtils.clamp(
    -(player.pos.x * seg.x + player.pos.z * seg.z) / segLenSq, 0, 1,
  );
  const closest = player.pos.clone().add(seg.multiplyScalar(tClosest));
  if (Math.hypot(closest.x, closest.z) < 7.2
      && Math.hypot(player.pos.x, player.pos.z) > 7.2
      && Math.hypot(dest.x, dest.z) > 7.2) {
    const side = dest.x >= player.pos.x ? 1 : -1;
    waypoints.push(new THREE.Vector3(side * 8.6, 1.7, 0));
  }
  waypoints.push(dest);
  autoWalk = { waypoints, philosopher: p };
}

function faceToward(point) {
  const dx = point.x - player.pos.x;
  const dz = point.z - player.pos.z;
  player.yaw = Math.atan2(dx, -dz);
  player.pitch = -0.03;
}

// ---------- 输入：键盘 / 拖动环视 / 点击人物 / 摇杆 ----------
window.addEventListener('keydown', (e) => {
  if (e.target === $('dlg-input')) {
    if (e.key === 'Escape') closeDialogue();
    return;
  }
  keys.add(e.key.toLowerCase());
  if (e.key === 'Escape') closeDialogue();
  if ((e.key === 'e' || e.key === 'E' || e.key === ' ') && nearest && started) {
    e.preventDefault();
    goTalk(nearest);
  }
});
window.addEventListener('keyup', (e) => keys.delete(e.key.toLowerCase()));

let dragging = null;
canvas.addEventListener('pointerdown', (e) => {
  dragging = { x: e.clientX, y: e.clientY, moved: 0 };
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove', (e) => {
  if (!dragging || overview) return;
  const dx = e.clientX - dragging.x;
  const dy = e.clientY - dragging.y;
  dragging.moved += Math.abs(dx) + Math.abs(dy);
  dragging.x = e.clientX;
  dragging.y = e.clientY;
  player.yaw += dx * 0.0042;
  player.pitch = THREE.MathUtils.clamp(player.pitch - dy * 0.0032, -0.9, 0.9);
});
canvas.addEventListener('pointerup', (e) => {
  const wasClick = dragging && dragging.moved < 7;
  dragging = null;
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
  joy.active = true;
  joystick.setPointerCapture(e.pointerId);
  joyMove(e);
});
joystick.addEventListener('pointermove', (e) => { if (joy.active) joyMove(e); });
const joyEnd = () => {
  joy.active = false;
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

function startRoam() {
  started = true;
  $('start-overlay').style.display = 'none';
}
$('start-btn').addEventListener('click', startRoam);

// ---------- 主循环 ----------
let nearest = null;
const clock = new THREE.Clock();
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

function tick() {
  requestAnimationFrame(tick);
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = clock.elapsedTime;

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

  // 哲学家待机浮动 + 朝向玩家（靠近时）
  figures.forEach((f) => {
    f.group.position.y = Math.sin(t * 1.6 + f.phase) * 0.045;
    const d = player.pos.distanceTo(f.group.position);
    if (d < 7) {
      const targetYaw = Math.atan2(player.pos.x - f.group.position.x, player.pos.z - f.group.position.z);
      let diff = targetYaw - f.group.rotation.y;
      while (diff > Math.PI) diff -= Math.PI * 2;
      while (diff < -Math.PI) diff += Math.PI * 2;
      f.group.rotation.y += diff * Math.min(1, dt * 3);
    }
    const highlighted = (nearest && nearest.id === f.data.id) || (active && active.id === f.data.id);
    f.ring.material.opacity += ((highlighted ? 0.95 : 0.25) - f.ring.material.opacity) * Math.min(1, dt * 6);
    f.ring.scale.setScalar(highlighted ? 1 + Math.sin(t * 4) * 0.07 : 1);
  });

  if (started && !overview) {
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
      if (dist < 0.4 && autoWalk.waypoints.length > 1) {
        autoWalk.waypoints.shift();
      } else if (dist < 0.35) {
        const p = autoWalk.philosopher;
        autoWalk = null;
        faceToward(new THREE.Vector3(p.pos[0], 1.7, p.pos[1]));
        openDialogue(p);
      } else {
        // 自动行走时镜头平滑转向行进方向
        const desiredYaw = Math.atan2(to.x, -to.z);
        let diff = desiredYaw - player.yaw;
        while (diff > Math.PI) diff -= Math.PI * 2;
        while (diff < -Math.PI) diff += Math.PI * 2;
        player.yaw += diff * Math.min(1, dt * 3.2);
        player.pos.add(to.normalize().multiplyScalar(Math.min(dist, 6.4 * dt)));
      }
    }
    collide(player.pos);
  }

  // 最近哲学家提示
  nearest = null;
  let nearestDist = 4.6;
  PHILOSOPHERS.forEach((p) => {
    const d = Math.hypot(player.pos.x - p.pos[0], player.pos.z - p.pos[1]);
    if (d < nearestDist) {
      nearestDist = d;
      nearest = p;
    }
  });
  const hint = $('hint');
  if (nearest && started && !overview && (!active || active.id !== nearest.id)) {
    hint.textContent = `与${nearest.zh}交谈（E）`;
    hint.style.display = 'block';
    hint.onclick = () => goTalk(nearest);
  } else {
    hint.style.display = 'none';
  }

  // 相机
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

  renderer.render(scene, camera);
}
applyEnv(DAY);
tick();

// 供自动化验证读取的最小状态（不含任何敏感信息）
window.__philo3d = {
  get started() { return started; },
  get activeId() { return active ? active.id : null; },
  get demoMode() { return demoMode; },
  get playerPos() { return [player.pos.x, player.pos.z]; },
  philosophers: PHILOSOPHERS.map((p) => p.id),
  start: startRoam,
  goTalkById(id) {
    const p = PHILOSOPHERS.find((x) => x.id === id);
    if (p) goTalk(p);
  },
};
