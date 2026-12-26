import * as THREE from 'three';
import { canvasTexture } from './scene';

// Seamless mineral veins and pits. All three PBR maps sample the same height field.
export function marble() {
  const n = 512;
  const height = new Float32Array(n * n);
  const rough = new Uint8Array(n * n);
  const map = canvasTexture(n, n, ctx => {
    const image = ctx.createImageData(n, n);
    const pixels = image.data;
    const { sin, cos, abs, exp, PI } = Math;
    for (let y = 0; y < n; y++) {
      const v = y * 2 * PI / n;
      for (let x = 0; x < n; x++) {
        const u = x * 2 * PI / n;
        const i = x + y * n;
        const grain = Math.random() - .5;
        const quartz = cos(6*u + 4*v) * sin(7*v - 3*u) + .45 * cos(17*u - 11*v);
        const fold = sin(2*u - v) + .6 * sin(3*v + 2*u) + .24 * quartz;
        const seam = 2*u + v + .47 * fold + .042 * sin(27*u + 19*v) + .03 * grain;
        const vein = exp(-abs(sin(seam)) * 44) + .38 * exp(-abs(sin(seam + .33 * quartz)) * 55);
        const d = 5 * fold + 5 * quartz + 10 * grain - 43 * vein;
        pixels[4*i] = 234 + d;
        pixels[4*i+1] = 228 + d + 4 * vein;
        pixels[4*i+2] = 218 + d + 11 * vein;
        pixels[4*i+3] = 255;
        height[i] = fold * 1.4 + quartz * .46 - vein * .42 + grain * .115;
        rough[i] = 211 + 9 * quartz + 18 * vein + 20 * grain;
      }
    }
    ctx.putImageData(image, 0, 0);
  });
  const normalMap = canvasTexture(n, n, ctx => {
    const image = ctx.createImageData(n, n);
    for (let i = 0; i < height.length; i++) {
      const x = i % n, row = i - x;
      const dx = height[row + (x+n-1)%n] - height[row + (x+1)%n];
      const dy = height[(i+n)%height.length] - height[(i+height.length-n)%height.length];
      const k = 127 / Math.hypot(dx, dy, 1);
      image.data.set([128 + dx*k, 128 + dy*k, 128 + k, 255], i*4);
    }
    ctx.putImageData(image, 0, 0);
  });
  const roughnessMap = canvasTexture(n, n, ctx => {
    const image = ctx.createImageData(n, n);
    rough.forEach((r, i) => image.data.set([r, r, r, 255], i*4));
    ctx.putImageData(image, 0, 0);
  });
  normalMap.colorSpace = roughnessMap.colorSpace = THREE.NoColorSpace;
  for (const tex of [map, normalMap, roughnessMap]) {
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  }
  return { map, normalMap, roughnessMap };
}

export function glass() {
  return canvasTexture(384, 1024, ctx => {
    const palette = ['#346691', '#8acdf4', '#eab454', '#a83b32', '#ffebbb', '#547796'];
    ctx.strokeStyle = '#372a22';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(8, 1024);
    ctx.lineTo(8, 245);
    ctx.quadraticCurveTo(16, 96, 192, 8);
    ctx.quadraticCurveTo(368, 96, 376, 245);
    ctx.lineTo(376, 1024);
    ctx.closePath();
    ctx.stroke();
    ctx.clip();
    for (let row = 0; row < 34; row++) {
      for (let col = 0; col < 8; col++) {
        ctx.save();
        ctx.translate(col * 64 + (row % 2) * 32, row * 32);
        ctx.rotate(Math.PI / 4);
        ctx.fillStyle = palette[(row * row + col * 7 + row * col) % palette.length];
        ctx.fillRect(-23, -23, 46, 46);
        ctx.strokeRect(-23, -23, 46, 46);
        ctx.restore();
      }
    }
    function rosette(x, y, r) {
      ctx.save();
      ctx.translate(x, y);
      for (let i = 0; i < 12; i++) {
        ctx.rotate(Math.PI / 6);
        ctx.fillStyle = palette[i % 2 ? 0 : 3];
        ctx.beginPath();
        ctx.ellipse(0, r * .56, r * .14, r * .42, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      for (const radius of [1, .85, .25]) {
        ctx.beginPath();
        ctx.arc(0, 0, r * radius, 0, Math.PI * 2);
        ctx.stroke();
        if (radius < .5) { ctx.fillStyle = '#ffe8a3'; ctx.fill(); }
      }
      ctx.restore();
    }
    rosette(192, 185, 113);
    for (const x of [100, 284]) {
      for (const y of [420, 640, 860]) rosette(x, y, 80);
    }
    ctx.fillStyle = '#584531';
    for (const x of [12, 184, 356]) ctx.fillRect(x, 298, 16, 726);
    for (const y of [290, 525, 745, 975]) ctx.fillRect(0, y, 384, 10);
  });
}

export function pavement(stone) {
  return canvasTexture(1200, 2000, ctx => {
    ctx.fillStyle = '#48413d';
    ctx.fillRect(0, 0, 1200, 2000);
    for (let y = 0; y < 2000; y += 100) {
      for (let x = 0; x < 1200; x += 100) {
        ctx.drawImage(stone.image, x + 1, y + 1, 99, 99);
        ctx.fillStyle = 'rgba(75,66,58,' + (.08 + Math.random() * .09) + ')';
        ctx.fillRect(x, y, 100, 100);
      }
    }
    // Project the leaded colors onto the paving before lighting and tone mapping.
    const projection = caustic().image;
    for (let z = 200; z <= 1800; z += 400) {
      ctx.save();
      ctx.translate(654, z - 143);
      ctx.rotate(-.214);
      ctx.globalCompositeOperation = 'multiply';
      ctx.drawImage(projection, -450, -130, 900, 260);
      ctx.restore();
    }
    for (const x of [332, 850]) {
      ctx.fillStyle = '#514c49';
      ctx.fillRect(x, 0, 18, 2000);
      ctx.fillRect(x + (x < 600 ? 26 : -12), 0, 4, 2000);
    }
    for (let y = 0; y <= 2000; y += 400) {
      ctx.fillRect(350, y - 8, 500, 16);
      for (const x of [252, 948]) {
        const shade = ctx.createRadialGradient(x, y, 20, x, y, 130);
        shade.addColorStop(0, '#211914cc');
        shade.addColorStop(1, '#21191400');
        ctx.fillStyle = shade;
        ctx.fillRect(x - 130, y - 130, 260, 260);
      }
      ctx.fillStyle = '#514c49';
    }
  });
}

// One light map per bay. Its long axis follows the afternoon sun.
export function caustic() {
  return canvasTexture(768, 256, ctx => {
    ctx.filter = 'blur(15px) saturate(67%)';
    const colors = ['#ffc569', '#508ad8', '#4899d8', '#d35e50', '#fff1dd'];
    for (let x = 40; x < 715; x += 57) {
      for (let y = 48; y < 222; y += 45) {
        ctx.fillStyle = colors[Math.floor(Math.random() * colors.length)];
        ctx.globalAlpha = .72 + Math.random() * .25;
        ctx.fillRect(x, y, 55, 36);
      }
    }
  });
}
