// Run with Node and FFmpeg: node tools/prepare-socrates.mjs
// The original P0 portraits stay untouched. Each small matte is sampled together
// with its source texture, so no second copy of the six color images is needed.
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const source = fileURLToPath(new URL('../philoagents-ui/public/assets/portraits/socrates/', import.meta.url));
const out = join(source, 'layers');
mkdirSync(out, { recursive: true });
function ffmpeg(args, input) {
  return execFileSync('ffmpeg', ['-loglevel', 'error', '-y', ...args], { input, maxBuffer: 4_000_000 });
}
function save(name, pixels, format, filter) {
  ffmpeg(['-f', 'rawvideo', '-pixel_format', format, '-video_size', '600x1008', '-i', 'pipe:0',
    '-vf', filter, '-frames:v', '1', '-compression_level', '9', join(out, name + '.png')], pixels);
}

// Hand-traced hair, ears, beard, clasp and shoulders in 300 x 504 art coordinates.
// Each row is [y, left edge, right edge]. Rows below the shoulders are opaque.
const outlines = {
  calm: [[41,164,168],[44,141,196],[51,124,212],[70,102,232],[86,94,248],
    [103,86,259],[123,83,261],[143,86,268],[158,91,262],[181,89,258],
    [197,85,249],[210,84,248],[220,84,226],[245,85,219],[253,87,220],[263,89,256],
    [270,72,278],[277,51,302],[286,39,303],[292,17,304],[301,-1,305]],
  questioning: [[46,156,186],[49,135,200],[60,117,221],[82,98,245],[100,90,261],
    [119,85,268],[143,87,269],[158,90,273],[177,86,265],[193,82,259],
    [204,80,262],[212,79,250],[225,79,247],[235,78,226],[256,80,216],[264,81,232],
    [269,81,258],[281,57,300],[284,39,302],[292,29,304],[302,-2,305]],
  laughing: [[46,151,165],[51,129,190],[60,115,211],[82,98,235],[103,87,251],[123,82,262],
    [139,83,261],[156,87,267],[178,82,260],[193,79,255],[206,79,252],
    [222,79,245],[235,79,237],[241,80,220],[255,82,214],[264,81,233],
    [270,66,264],[277,49,280],[283,36,302],[290,21,304],[297,-3,305]],
  serious: [[49,143,166],[55,111,190],[67,95,205],[88,78,228],[108,67,239],[129,64,240],
    [149,68,246],[163,73,243],[178,73,237],[193,77,232],[211,74,230],[223,74,214],
    [242,75,209],[254,77,206],[264,77,240],[274,62,270],[280,43,301],
    [289,29,303],[300,-3,305]],
  thinking: [[51,132,155],[56,113,181],[66,97,202],[87,78,225],[103,68,237],[121,61,241],
    [146,61,246],[161,68,242],[184,71,237],[203,76,233],[217,74,220],[235,75,212],
    [256,78,211],[263,79,237],[274,62,271],[280,44,301],[290,29,304],[302,-3,305]],
  surprised: [[49,137,158],[54,117,187],[66,98,207],[88,82,230],[110,72,242],[133,69,243],
    [147,70,249],[164,76,244],[185,80,238],[203,79,234],[215,79,229],[228,79,216],
    [244,80,211],[254,81,208],[264,81,233],[276,58,274],[280,42,301],
    [288,32,303],[299,-3,305]],
};

for (const [name, rows] of Object.entries(outlines)) {
  const alpha = Buffer.alloc(600 * 1008);
  for (let i = 1; i < rows.length; i++) {
    const [y0, l0, r0] = rows[i-1];
    const [y1, l1, r1] = rows[i];
    for (let y = 2*y0; y < 2*y1; y++) {
      const f = (y * .5 - y0) / (y1 - y0);
      const start = Math.max(0, Math.round(2 * (l0 + f * (l1-l0))));
      const end = Math.min(600, Math.round(2 * (r0 + f * (r1-r0))));
      alpha.fill(255, y*600 + start, y*600 + end);
    }
  }
  alpha.fill(255, rows.at(-1)[0] * 1200);
  save(name, alpha, 'gray', 'gblur=sigma=3.6,scale=300:504');
}

// Extend a clear strip of the original window behind the entire silhouette.
// Reflected repeats leave enough bleed for a camera pan, even at the hairline.
const photo = ffmpeg(['-i', join(source, 'socrates-calm.png'), '-vf', 'scale=600:1008',
  '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1']);
const background = Buffer.alloc(photo.length);
for (let y = 0; y < 1008; y++) {
  for (let x = 0; x < 600; x++) {
    const sx = 119 - Math.abs(x % 238 - 119);
    const sy = 487 - Math.abs(y % 974 - 487);
    const offset = (sy * 600 + sx) * 3;
    photo.copy(background, (y * 600 + x) * 3, offset, offset + 3);
  }
}
save('glass', background, 'rgb24', 'gblur=sigma=6,scale=300:504');

// Shared foreground veil, independent of expression and background.
const veil = Buffer.alloc(600 * 1008);
function spot(cx, cy, radius, peak) {
  for (let y = Math.max(0, cy-radius); y <= Math.min(1007,cy+radius); y++) {
    for (let x = Math.max(0, cx-radius); x <= Math.min(599,cx+radius); x++) {
      const d = ((x-cx)**2 + (y-cy)**2) / radius**2;
      const i = y*600 + x;
      veil[i] = Math.min(255, veil[i] + peak * Math.max(0, 1-d)**3);
    }
  }
}
spot(92, 320, 316, 83);
spot(521, 65, 236, 54);
for (let i = 1; i <= 62; i++) {
  const x = i * 163 % 571;
  const y = (31 * i * i + 253 * i) % 985;
  if (x < 167 || x > 473 || y > 547) spot(x, y, 3 + i%5, 230);
}
save('veil', veil, 'gray', 'gblur=sigma=.85');
