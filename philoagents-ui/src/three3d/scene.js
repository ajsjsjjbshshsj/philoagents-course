// 哲学小镇 3D 场景：古希腊大理石柱廊 + 中世纪哥特彩窗礼拜堂，
// 围着中央喷泉广场。全部用 Three.js 基础几何体 + Canvas 程序化纹理搭建，
// 不依赖外部模型文件，后续可用 Maya/Blender 导出的 glTF 逐个替换建筑。
import * as THREE from 'three';

const MARBLE = 0xf2ead8;
const MARBLE_DARK = 0xd8cdb2;
const DEEP_BLUE = 0x1f2a44;
const GOLD = 0xc9a227;
const STONE = 0x8a8578;
const ROOF = 0x3a4a6a;

export function canvasTexture(w, h, draw) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  draw(canvas.getContext('2d'), w, h);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function pavementTexture() {
  const tex = canvasTexture(512, 512, (ctx, w, h) => {
    ctx.fillStyle = '#cfc4a8';
    ctx.fillRect(0, 0, w, h);
    const cell = 64;
    for (let y = 0; y < h / cell; y += 1) {
      for (let x = 0; x < w / cell; x += 1) {
        const shade = 196 + ((x + y) % 2) * 14 + Math.floor(Math.random() * 8);
        ctx.fillStyle = `rgb(${shade},${shade - 12},${shade - 42})`;
        ctx.fillRect(x * cell + 2, y * cell + 2, cell - 4, cell - 4);
      }
    }
    ctx.strokeStyle = 'rgba(90,80,60,0.55)';
    ctx.lineWidth = 3;
    for (let i = 0; i <= w / cell; i += 1) {
      ctx.beginPath(); ctx.moveTo(i * cell, 0); ctx.lineTo(i * cell, h); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i * cell); ctx.lineTo(w, i * cell); ctx.stroke();
    }
  });
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(10, 10);
  return tex;
}

function stainedGlassTexture() {
  return canvasTexture(256, 384, (ctx, w, h) => {
    const colors = ['#2e4a9a', '#9a2e4a', '#c9a227', '#2e7a6a', '#5a2e8a', '#d86a2e'];
    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, w, h);
    const cols = 4;
    const rows = 6;
    for (let y = 0; y < rows; y += 1) {
      for (let x = 0; x < cols; x += 1) {
        ctx.fillStyle = colors[(x * 3 + y * 5) % colors.length];
        const px = (x * w) / cols;
        const py = (y * h) / rows;
        ctx.beginPath();
        ctx.moveTo(px + w / cols / 2, py + 4);
        ctx.lineTo(px + w / cols - 4, py + h / rows / 2);
        ctx.lineTo(px + w / cols / 2, py + h / rows - 4);
        ctx.lineTo(px + 4, py + h / rows / 2);
        ctx.closePath();
        ctx.fill();
      }
    }
    ctx.strokeStyle = '#14141f';
    ctx.lineWidth = 5;
    ctx.strokeRect(0, 0, w, h);
  });
}

function roseWindowTexture() {
  return canvasTexture(256, 256, (ctx, w, h) => {
    const colors = ['#2e4a9a', '#9a2e4a', '#c9a227', '#2e7a6a', '#5a2e8a'];
    ctx.fillStyle = '#14141f';
    ctx.fillRect(0, 0, w, h);
    const cx = w / 2;
    const cy = h / 2;
    for (let ring = 3; ring >= 1; ring -= 1) {
      const petals = ring * 6;
      for (let i = 0; i < petals; i += 1) {
        const a = (i / petals) * Math.PI * 2;
        ctx.fillStyle = colors[(i + ring) % colors.length];
        ctx.beginPath();
        ctx.arc(cx + Math.cos(a) * ring * 34, cy + Math.sin(a) * ring * 34, 26, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.fillStyle = '#c9a227';
    ctx.beginPath();
    ctx.arc(cx, cy, 30, 0, Math.PI * 2);
    ctx.fill();
  });
}

export function nameSprite(text, sub) {
  const tex = canvasTexture(384, 128, (ctx, w, h) => {
    ctx.fillStyle = 'rgba(20,26,44,0.78)';
    const r = 26;
    ctx.beginPath();
    ctx.roundRect(6, 14, w - 12, h - 28, r);
    ctx.fill();
    ctx.strokeStyle = '#c9a227';
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.fillStyle = '#f5edd8';
    ctx.textAlign = 'center';
    ctx.font = 'bold 44px "Microsoft YaHei", sans-serif';
    ctx.fillText(text, w / 2, 66);
    ctx.fillStyle = '#c9b98a';
    ctx.font = '26px "Microsoft YaHei", sans-serif';
    ctx.fillText(sub || '', w / 2, 102);
  });
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }),
  );
  sprite.scale.set(2.45, 0.82, 1);
  return sprite;
}

function mat(color, opts = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.05, ...opts });
}

function box(w, h, d, color, x = 0, y = 0, z = 0, opts) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color, opts));
  mesh.position.set(x, y, z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function cylinder(rt, rb, h, color, x = 0, y = 0, z = 0, seg = 20, opts) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), mat(color, opts));
  mesh.position.set(x, y, z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

// 三角形山墙（希腊神庙 pediment / 哥特屋顶共用）
function prism(width, height, depth, color) {
  const shape = new THREE.Shape();
  shape.moveTo(-width / 2, 0);
  shape.lineTo(width / 2, 0);
  shape.lineTo(0, height);
  shape.closePath();
  const geo = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false });
  geo.translate(0, 0, -depth / 2);
  const mesh = new THREE.Mesh(geo, mat(color));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

export function column(height = 6, fluted = false) {
  const group = new THREE.Group();
  group.add(box(0.9, 0.35, 0.9, MARBLE_DARK, 0, 0.18, 0));
  const shaft = cylinder(0.32, 0.38, height - 0.9, MARBLE, 0, height / 2, 0, fluted ? 128 : 14);
  group.add(shaft);
  if (fluted) {
    const { position, uv } = shaft.geometry.attributes;
    for (let i = 0; i < position.count; i++) {
      const scale = 1 - 0.052 * Math.abs(Math.sin(uv.getX(i) * Math.PI * 16));
      position.setXYZ(i, position.getX(i) * scale, position.getY(i), position.getZ(i) * scale);
    }
    shaft.geometry.computeVertexNormals();
    for (const [y, radius, thickness] of [[0.37, .47, .10], [.45, .42, .08], [.53, .39, .07],
      [height - .72, .36, .08], [height - .6, .41, .16], [height - .49, .49, .07]]) {
      group.add(cylinder(radius, radius * 1.04, thickness, MARBLE, 0, y, 0, 32));
    }
  } else {
    // 柱身凹槽用细圆环暗示，避免高面数
    for (let i = 1; i <= 3; i += 1) {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(0.36, 0.035, 8, 20),
        mat(MARBLE_DARK),
      );
      ring.rotation.x = Math.PI / 2;
      ring.position.y = (height / 4) * i;
      group.add(ring);
    }
  }
  group.add(box(0.95, 0.3, 0.95, MARBLE_DARK, 0, height - 0.32, 0));
  group.add(box(1.1, 0.22, 1.1, MARBLE, 0, height - 0.08, 0));
  return group;
}

function buildTemple(colliders) {
  // 北侧希腊神庙：台基 + 双排柱廊 + 山墙
  const temple = new THREE.Group();
  temple.position.set(0, 0, -30);
  temple.add(box(26, 0.6, 14, MARBLE_DARK, 0, 0.3, 0));
  temple.add(box(24, 0.6, 12, MARBLE, 0, 0.9, 0));
  temple.add(box(22, 0.5, 10.5, MARBLE_DARK, 0, 1.45, 0));
  const colH = 6.4;
  for (let i = 0; i < 8; i += 1) {
    const x = -9.8 + i * 2.8;
    const front = column(colH);
    front.position.set(x, 1.7, 4.2);
    temple.add(front);
    const back = column(colH);
    back.position.set(x, 1.7, -4.2);
    temple.add(back);
    colliders.push({ x, z: -30 + 4.2, r: 0.8 });
  }
  for (let i = 0; i < 3; i += 1) {
    const z = -2.8 + i * 2.8;
    const left = column(colH);
    left.position.set(-9.8, 1.7, z);
    temple.add(left);
    const right = column(colH);
    right.position.set(9.8, 1.7, z);
    temple.add(right);
  }
  temple.add(box(21.5, 0.7, 10, MARBLE, 0, 1.7 + colH + 0.35, 0));
  const pediment = prism(21.5, 2.6, 9.6, MARBLE);
  pediment.position.y = 1.7 + colH + 0.7;
  temple.add(pediment);
  const trim = box(21.7, 0.28, 10.2, GOLD, 0, 1.7 + colH + 0.72, 0);
  temple.add(trim);
  // 内殿墙 + 深蓝门洞
  temple.add(box(15, 5.6, 6.5, 0xe6dcc2, 0, 1.7 + 2.8, -0.6));
  temple.add(box(3.2, 4.6, 0.3, DEEP_BLUE, 0, 1.7 + 2.3, 2.72));
  colliders.push({ x: 0, z: -30.6, r: 8.5 });
  return temple;
}

function buildChapel(glassMats, colliders) {
  // 东侧哥特礼拜堂：尖拱彩窗 + 玫瑰窗 + 双尖塔
  const chapel = new THREE.Group();
  chapel.position.set(31, 0, -4);
  chapel.rotation.y = -Math.PI / 2;
  const wall = 0x6a7080;
  chapel.add(box(15, 8, 10, wall, 0, 4, 0));
  const roof = prism(15.6, 4.2, 10.6, ROOF);
  roof.rotation.y = Math.PI / 2;
  roof.position.y = 8;
  chapel.add(roof);
  const glassTex = stainedGlassTexture();
  const glassMat = new THREE.MeshStandardMaterial({
    map: glassTex,
    emissive: 0xffffff,
    emissiveMap: glassTex,
    emissiveIntensity: 0.25,
    roughness: 0.4,
  });
  glassMats.push(glassMat);
  for (let i = -1; i <= 1; i += 1) {
    const win = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 5), glassMat);
    win.position.set(i * 4.4, 4.2, 5.06);
    chapel.add(win);
    const arch = prism(2.6, 1.3, 0.25, wall);
    arch.position.set(i * 4.4, 6.7, 5.02);
    chapel.add(arch);
    // 飞扶壁
    const buttress = box(0.7, 6.4, 1.1, 0x5a6070, i * 4.4 + 2.2, 3.2, 5.4);
    buttress.rotation.x = 0.16;
    chapel.add(buttress);
  }
  const roseTex = roseWindowTexture();
  const roseMat = new THREE.MeshStandardMaterial({
    map: roseTex,
    emissive: 0xffffff,
    emissiveMap: roseTex,
    emissiveIntensity: 0.3,
    roughness: 0.4,
  });
  glassMats.push(roseMat);
  const rose = new THREE.Mesh(new THREE.CircleGeometry(2.1, 36), roseMat);
  rose.position.set(0, 9.4, 5.06);
  chapel.add(rose);
  const roseRing = new THREE.Mesh(new THREE.TorusGeometry(2.15, 0.14, 10, 40), mat(MARBLE_DARK));
  roseRing.position.copy(rose.position);
  chapel.add(roseRing);
  // 双尖塔
  [-6.4, 6.4].forEach((x) => {
    chapel.add(box(2.6, 11, 2.6, wall, x, 5.5, 4.2));
    const spire = new THREE.Mesh(new THREE.ConeGeometry(2.1, 5.4, 4), mat(ROOF));
    spire.position.set(x, 13.7, 4.2);
    spire.rotation.y = Math.PI / 4;
    spire.castShadow = true;
    chapel.add(spire);
    const finial = cylinder(0.05, 0.05, 1.4, GOLD, x, 17.1, 4.2, 8, { metalness: 0.7, roughness: 0.3 });
    chapel.add(finial);
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 10), mat(GOLD, { metalness: 0.7, roughness: 0.3 }));
    tip.position.set(x, 17.9, 4.2);
    chapel.add(tip);
  });
  chapel.add(box(3, 4.8, 0.35, DEEP_BLUE, 0, 2.4, 5.08));
  colliders.push({ x: 31, z: -4, r: 9 });
  return chapel;
}

function buildColonnade(colliders) {
  // 西侧半圆柱廊（雅典学院式弧形回廊）
  const group = new THREE.Group();
  const center = new THREE.Vector3(-34, 0, 4);
  const radius = 11;
  const colH = 5.6;
  const tops = [];
  for (let i = 0; i <= 10; i += 1) {
    const a = Math.PI * (0.15 + (i / 10) * 0.7);
    const x = center.x + Math.cos(a) * radius;
    const z = center.z + Math.sin(a) * radius;
    const col = column(colH);
    col.position.set(x, 0.5, z);
    group.add(col);
    group.add(box(1.6, 0.5, 1.6, MARBLE_DARK, x, 0.25, z));
    tops.push(new THREE.Vector3(x, 0.5 + colH + 0.3, z));
    colliders.push({ x, z, r: 0.8 });
  }
  for (let i = 0; i < tops.length - 1; i += 1) {
    const a = tops[i];
    const b = tops[i + 1];
    const len = a.distanceTo(b);
    const beam = box(len + 0.6, 0.55, 1.1, MARBLE);
    beam.position.copy(a).add(b).multiplyScalar(0.5);
    beam.lookAt(b.x, beam.position.y, b.z);
    beam.rotateY(Math.PI / 2);
    group.add(beam);
  }
  return group;
}

function buildFountain() {
  const group = new THREE.Group();
  const basin = cylinder(4.4, 4.7, 0.9, MARBLE_DARK, 0, 0.45, 0, 36);
  group.add(basin);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(4.4, 0.22, 10, 44), mat(MARBLE));
  rim.rotation.x = Math.PI / 2;
  rim.position.y = 0.92;
  rim.castShadow = true;
  group.add(rim);
  const water = new THREE.Mesh(
    new THREE.CircleGeometry(4.15, 36),
    new THREE.MeshStandardMaterial({
      color: 0x2e6a9a, roughness: 0.15, metalness: 0.1, transparent: true, opacity: 0.88,
    }),
  );
  water.rotation.x = -Math.PI / 2;
  water.position.y = 0.82;
  group.add(water);
  group.add(cylinder(0.32, 0.5, 2.4, MARBLE, 0, 1.6, 0, 16));
  const bowl = cylinder(1.5, 0.7, 0.5, MARBLE, 0, 2.95, 0, 24);
  group.add(bowl);
  group.add(cylinder(0.14, 0.22, 1.1, MARBLE, 0, 3.7, 0, 12));
  const orb = new THREE.Mesh(
    new THREE.SphereGeometry(0.42, 20, 16),
    mat(GOLD, { metalness: 0.75, roughness: 0.25 }),
  );
  orb.position.y = 4.55;
  orb.castShadow = true;
  group.add(orb);
  // 水花粒子
  const count = 260;
  const positions = new Float32Array(count * 3);
  const speeds = new Float32Array(count);
  for (let i = 0; i < count; i += 1) {
    const a = Math.random() * Math.PI * 2;
    const r = Math.random() * 1.3;
    positions[i * 3] = Math.cos(a) * r;
    positions[i * 3 + 1] = 3.1 + Math.random() * 1.4;
    positions[i * 3 + 2] = Math.sin(a) * r;
    speeds[i] = 0.6 + Math.random() * 0.9;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const drops = new THREE.Points(geo, new THREE.PointsMaterial({
    color: 0xbfe0f5, size: 0.09, transparent: true, opacity: 0.85,
  }));
  group.add(drops);
  return { group, water, drops, speeds };
}

function tree(x, z, scale = 1) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.add(cylinder(0.16 * scale, 0.26 * scale, 1.8 * scale, 0x5a4632, 0, 0.9 * scale, 0, 10));
  const greens = [0x4a7a3a, 0x5a8a44, 0x3e6e34];
  for (let i = 0; i < 3; i += 1) {
    const blob = new THREE.Mesh(
      new THREE.SphereGeometry((1.15 - i * 0.22) * scale, 14, 12),
      mat(greens[i % greens.length], { roughness: 1 }),
    );
    blob.position.set((Math.random() - 0.5) * 0.5, (2.1 + i * 0.75) * scale, (Math.random() - 0.5) * 0.5);
    blob.castShadow = true;
    group.add(blob);
  }
  return group;
}

function brazier(x, z, flames, lights) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.add(cylinder(0.14, 0.3, 1.15, 0x3a3a42, 0, 0.58, 0, 10));
  group.add(cylinder(0.55, 0.3, 0.4, 0x4a4a54, 0, 1.32, 0, 14));
  const flame = new THREE.Mesh(
    new THREE.ConeGeometry(0.34, 0.95, 12),
    new THREE.MeshStandardMaterial({
      color: 0xff9a2e, emissive: 0xff7a1e, emissiveIntensity: 1.6,
      transparent: true, opacity: 0.9,
    }),
  );
  flame.position.y = 1.95;
  flame.visible = false;
  group.add(flame);
  flames.push(flame);
  const light = new THREE.PointLight(0xff9a3e, 0, 13, 1.8);
  light.position.set(x, 2.2, z);
  lights.push(light);
  return { group, light };
}

export function buildPhilosopherFigure(p) {
  const group = new THREE.Group();
  group.position.set(p.pos[0], 0, p.pos[1]);
  group.lookAt(0, 0, 0);
  // 基座光环（靠近/选中时点亮）
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.85, 1.05, 36),
    new THREE.MeshBasicMaterial({ color: GOLD, transparent: true, opacity: 0.25, side: THREE.DoubleSide }),
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.04;
  group.add(ring);
  // 长袍下摆 + 躯干
  const robe = new THREE.Mesh(new THREE.CylinderGeometry(0.4, 0.64, 1.5, 18), mat(p.color));
  robe.position.y = 0.75;
  robe.castShadow = true;
  group.add(robe);
  const torso = cylinder(0.34, 0.46, 0.85, p.color, 0, 1.72, 0, 16);
  group.add(torso);
  // 披肩 / 腰带
  const sash = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.09, 10, 22), mat(p.accent, { roughness: 0.6 }));
  sash.rotation.x = Math.PI / 2.4;
  sash.position.y = 1.95;
  group.add(sash);
  // 手臂（垂放 + 一手持卷轴/书）
  [-1, 1].forEach((side) => {
    const arm = cylinder(0.11, 0.13, 0.85, p.color, side * 0.48, 1.62, 0.05, 10);
    arm.rotation.z = side * 0.35;
    group.add(arm);
    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 10), mat(0xe8c39a));
    hand.position.set(side * 0.63, 1.24, 0.08);
    group.add(hand);
  });
  const scroll = cylinder(0.09, 0.09, 0.62, 0xf5edd8, 0.63, 1.24, 0.22, 12);
  scroll.rotation.x = Math.PI / 2;
  group.add(scroll);
  // 头 + 头发 / 胡须
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.34, 20, 16), mat(0xecc9a3));
  head.position.y = 2.48;
  head.castShadow = true;
  group.add(head);
  const hair = new THREE.Mesh(
    new THREE.SphereGeometry(0.37, 20, 14, 0, Math.PI * 2, 0, Math.PI * 0.55),
    mat(p.hair, { roughness: 1 }),
  );
  hair.position.y = 2.56;
  hair.rotation.x = -0.25;
  group.add(hair);
  if (p.female) {
    const bun = new THREE.Mesh(new THREE.SphereGeometry(0.2, 14, 12), mat(p.hair, { roughness: 1 }));
    bun.position.set(0, 2.72, -0.3);
    group.add(bun);
    const back = box(0.5, 0.9, 0.18, p.hair, 0, 2.15, -0.3, { roughness: 1 });
    group.add(back);
  }
  if (p.beard) {
    const beard = new THREE.Mesh(new THREE.ConeGeometry(0.26, 0.72, 14), mat(p.hair, { roughness: 1 }));
    beard.position.set(0, 2.08, 0.2);
    beard.rotation.x = 0.18;
    group.add(beard);
  }
  const label = nameSprite(p.zh, p.name);
  label.position.y = 3.22;
  group.add(label);
  group.traverse((obj) => {
    obj.userData.philosopherId = p.id;
  });
  return { group, ring, label };
}

export function buildWorld(scene) {
  const colliders = [{ x: 0, z: 0, r: 5.1 }];
  const glassMats = [];
  const flames = [];
  const flameLights = [];

  // 地面：外圈草地 + 中央石板广场 + 金色环纹
  const grass = new THREE.Mesh(
    new THREE.CircleGeometry(90, 48),
    mat(0x5d7d45, { roughness: 1 }),
  );
  grass.rotation.x = -Math.PI / 2;
  grass.position.y = -0.02;
  grass.receiveShadow = true;
  scene.add(grass);
  const plaza = new THREE.Mesh(
    new THREE.CircleGeometry(27, 56),
    new THREE.MeshStandardMaterial({ map: pavementTexture(), roughness: 0.9 }),
  );
  plaza.rotation.x = -Math.PI / 2;
  plaza.receiveShadow = true;
  scene.add(plaza);
  [26.2, 19.5, 8.5].forEach((r) => {
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(r - 0.22, r, 72),
      mat(GOLD, { metalness: 0.45, roughness: 0.4 }),
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.015;
    ring.receiveShadow = true;
    scene.add(ring);
  });
  // 四条放射石径
  for (let i = 0; i < 4; i += 1) {
    const path = box(3.4, 0.06, 17, 0xbfb294, 0, 0.03, 34);
    const holder = new THREE.Group();
    holder.rotation.y = (i * Math.PI) / 2 + Math.PI / 4;
    holder.add(path);
    scene.add(holder);
  }

  scene.add(buildTemple(colliders));
  scene.add(buildChapel(glassMats, colliders));
  scene.add(buildColonnade(colliders));
  const fountain = buildFountain();
  scene.add(fountain.group);

  // 南侧拱门（入口）+ 旗帜
  const gate = new THREE.Group();
  gate.position.set(0, 0, 30);
  [-4.4, 4.4].forEach((x) => {
    const col = column(6.8);
    col.position.set(x, 0, 0);
    gate.add(col);
    colliders.push({ x, z: 30, r: 0.9 });
  });
  gate.add(box(11.5, 0.8, 1.4, MARBLE, 0, 7.2, 0));
  const gatePediment = prism(11.5, 1.9, 1.5, MARBLE);
  gatePediment.position.y = 7.6;
  gate.add(gatePediment);
  [-2.6, 2.6].forEach((x) => {
    const banner = new THREE.Mesh(
      new THREE.PlaneGeometry(1.5, 3.6),
      mat(DEEP_BLUE, { side: THREE.DoubleSide, roughness: 0.9 }),
    );
    banner.position.set(x, 5.1, 0.75);
    gate.add(banner);
    const emblem = new THREE.Mesh(
      new THREE.CircleGeometry(0.42, 24),
      mat(GOLD, { side: THREE.DoubleSide, metalness: 0.5, roughness: 0.35 }),
    );
    emblem.position.set(x, 5.9, 0.77);
    gate.add(emblem);
  });
  scene.add(gate);

  // 树木与长椅、火盆
  const treeSpots = [
    [-24, -18, 1.2], [22, -20, 1.1], [25, 12, 1.25], [-25, 16, 1.05],
    [14, 24, 1], [-14, 24, 1.15], [30, -18, 1], [-30, -10, 1.2],
    [8, -24, 0.9], [-8, -24, 0.95],
  ];
  treeSpots.forEach(([x, z, s]) => {
    scene.add(tree(x, z, s));
    colliders.push({ x, z, r: 0.7 });
  });
  [[7, 7], [-7, 7], [7, -7], [-7, -7]].forEach(([x, z]) => {
    const { group, light } = brazier(x, z, flames, flameLights);
    scene.add(group);
    scene.add(light);
    colliders.push({ x, z, r: 0.75 });
  });
  [[10, 3, 0.6], [-10, 3, -0.6], [3, -11, 0], [-11, 12, Math.PI]].forEach(([x, z, ry]) => {
    const bench = new THREE.Group();
    bench.position.set(x, 0, z);
    bench.rotation.y = ry;
    bench.add(box(2.4, 0.16, 0.7, 0x7a5a3a, 0, 0.55, 0));
    bench.add(box(2.4, 0.7, 0.14, 0x7a5a3a, 0, 1.0, -0.32));
    bench.add(box(0.18, 0.55, 0.6, STONE, -1, 0.28, 0));
    bench.add(box(0.18, 0.55, 0.6, STONE, 1, 0.28, 0));
    scene.add(bench);
    colliders.push({ x, z, r: 1.1 });
  });

  // 告示牌（目标进度会重绘这张纹理）
  const boardCanvas = document.createElement('canvas');
  boardCanvas.width = 512;
  boardCanvas.height = 384;
  const boardTex = new THREE.CanvasTexture(boardCanvas);
  boardTex.colorSpace = THREE.SRGBColorSpace;
  const board = new THREE.Group();
  board.position.set(10.5, 0, 24.5);
  board.rotation.y = Math.PI + 0.35;
  board.add(box(0.22, 2.6, 0.22, 0x5a4632, -1.5, 1.3, 0));
  board.add(box(0.22, 2.6, 0.22, 0x5a4632, 1.5, 1.3, 0));
  const boardFace = new THREE.Mesh(
    new THREE.BoxGeometry(3.9, 2.7, 0.16),
    [
      mat(0x6a5138), mat(0x6a5138), mat(0x6a5138), mat(0x6a5138),
      new THREE.MeshStandardMaterial({ map: boardTex, roughness: 0.85 }),
      mat(0x6a5138),
    ],
  );
  boardFace.position.y = 2.5;
  boardFace.castShadow = true;
  board.add(boardFace);
  const boardRoof = prism(4.4, 0.8, 0.9, ROOF);
  boardRoof.position.y = 3.9;
  board.add(boardRoof);
  scene.add(board);
  colliders.push({ x: 10.5, z: 24.5, r: 1.4 });

  function drawBoard(title, lines) {
    const ctx = boardCanvas.getContext('2d');
    ctx.fillStyle = '#f0e4c4';
    ctx.fillRect(0, 0, 512, 384);
    ctx.strokeStyle = '#8a6a3a';
    ctx.lineWidth = 14;
    ctx.strokeRect(8, 8, 496, 368);
    ctx.fillStyle = '#2a2118';
    ctx.textAlign = 'center';
    ctx.font = 'bold 52px "Microsoft YaHei", sans-serif';
    ctx.fillText(title, 256, 84);
    ctx.font = '36px "Microsoft YaHei", sans-serif';
    lines.forEach((line, i) => {
      ctx.fillText(line, 256, 160 + i * 58);
    });
    boardTex.needsUpdate = true;
  }
  drawBoard('哲学小镇', ['与三位哲学家交谈', '进度 0 / 3']);

  // 云朵
  const clouds = new THREE.Group();
  for (let i = 0; i < 9; i += 1) {
    const cloud = new THREE.Group();
    const puffs = 3 + Math.floor(Math.random() * 3);
    for (let j = 0; j < puffs; j += 1) {
      const puff = new THREE.Mesh(
        new THREE.SphereGeometry(2.4 + Math.random() * 2, 14, 10),
        new THREE.MeshStandardMaterial({
          color: 0xffffff, transparent: true, opacity: 0.82, roughness: 1,
        }),
      );
      puff.scale.y = 0.45;
      puff.position.set(j * 2.6 - puffs, Math.random() * 0.7, Math.random() * 1.6);
      cloud.add(puff);
    }
    const a = Math.random() * Math.PI * 2;
    cloud.position.set(Math.cos(a) * (38 + Math.random() * 26), 30 + Math.random() * 10, Math.sin(a) * (38 + Math.random() * 26));
    clouds.add(cloud);
  }
  scene.add(clouds);

  // 星空（黄昏时显现）
  const starCount = 700;
  const starPos = new Float32Array(starCount * 3);
  for (let i = 0; i < starCount; i += 1) {
    const a = Math.random() * Math.PI * 2;
    const e = Math.random() * Math.PI * 0.45 + 0.08;
    const r = 150;
    starPos[i * 3] = Math.cos(a) * Math.cos(e) * r;
    starPos[i * 3 + 1] = Math.sin(e) * r;
    starPos[i * 3 + 2] = Math.sin(a) * Math.cos(e) * r;
  }
  const starGeo = new THREE.BufferGeometry();
  starGeo.setAttribute('position', new THREE.BufferAttribute(starPos, 3));
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
    color: 0xffffff, size: 0.55, transparent: true, opacity: 0,
  }));
  scene.add(stars);

  return { colliders, glassMats, flames, flameLights, fountain, clouds, stars, drawBoard };
}

export const DAY = {
  sky: new THREE.Color(0x9ec8e8),
  fog: new THREE.Color(0xc7ad90),
  sunColor: new THREE.Color(0xffdfb5),
  sunIntensity: 2.42,
  sunPos: new THREE.Vector3(-46, 25, 10),
  hemiSky: new THREE.Color(0xeeeaff),
  hemiGround: new THREE.Color(0xcebdad),
  hemiIntensity: 0.94,
  glass: 0.25,
  stars: 0,
  flame: 0,
};

export const DUSK = {
  sky: new THREE.Color(0x2a3358),
  fog: new THREE.Color(0x3a3a5e),
  sunColor: new THREE.Color(0xff9a4e),
  sunIntensity: 1.15,
  sunPos: new THREE.Vector3(-42, 13, 18),
  hemiSky: new THREE.Color(0x5a6aa8),
  hemiGround: new THREE.Color(0x3a3a4a),
  hemiIntensity: 0.42,
  glass: 1.25,
  stars: 0.95,
  flame: 26,
};
