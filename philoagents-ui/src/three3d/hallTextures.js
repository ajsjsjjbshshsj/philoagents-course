import * as THREE from 'three';
import { canvasTexture } from './scene';

// Fine grain and veins shared by the stone courses, shafts and paving.
export function marble() {
  return canvasTexture(512, 512, (ctx, w, h) => {
    const map = ctx.createImageData(w, h);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = (x + y * w) * 4;
        const fold = Math.sin(x / 35 + Math.sin(y / 17)) + Math.sin((x + y) / 9) * .25;
        const vein = Math.sin(x / 52 + y / 45 + fold + .05 * Math.sin(x + y / 2));
        const v = 233 + Math.random() * 13 + fold * 6 - 34 * Math.exp(-Math.abs(vein) * 29);
        map.data.set([v, v - 3, v - 8, 255], i);
      }
    }
    ctx.putImageData(map, 0, 0);
  });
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
        ctx.fillStyle = 'rgba(75,66,58,' + (.06 + Math.random() * .15) + ')';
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
    ctx.filter = 'blur(9px)';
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
