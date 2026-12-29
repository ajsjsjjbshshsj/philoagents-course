import * as THREE from 'three';
import { emotions, loadPortrait } from '../classes/SocratesPortrait.js';

const FADE_MS = 200;
const LAYERS = 'assets/portraits/socrates/layers/';
// Crown anchor and two eye centers in the matte's 300 × 504 coordinates.
const landmarks = {
  calm:        [174, 41, 115, 150, 168, 156],
  questioning: [179, 46, 114, 153, 167, 163],
  laughing:    [173, 46, 111, 148, 165, 155],
  serious:     [155, 49, 104, 171, 164, 173],
  thinking:    [153, 51, 108, 195, 166, 197],
  surprised:   [158, 49, 109, 160, 167, 162],
};

function layer() {
  return { photo: null, mask: null, anchor: new THREE.Vector2(), eyes: new THREE.Vector4() };
}

// Composite in one plane. All three depths share the same arched edge,
// and only the cutout changes during the P0 expression fade.
export function portraitSurface(id) {
  const layered = id === 'socrates';
  const uniforms = {
    plainPhoto: { value: true },
    previous: { value: layer() }, current: { value: layer() }, blend: { value: 1 },
    glass: { value: null }, veil: { value: null }, closed: { value: null },
    blink: { value: 0 }, breath: { value: 1 }, parallax: { value: 0 }, drift: { value: 0 },
  };
  const material = new THREE.ShaderMaterial({
    uniforms, toneMapped: false,
    defines: layered ? { LAYERED: 1 } : {},
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      struct Cutout { sampler2D photo; sampler2D mask; vec2 anchor; vec4 eyes; };
      uniform Cutout previous, current;
      uniform sampler2D glass, veil, closed;
      uniform float blend, parallax, breath, blink, drift;
      uniform bool plainPhoto;
      const vec2 size = vec2(300.,504.);
      vec2 uv(vec2 p) { return vec2(p.x, 1. - p.y); }

      vec3 eyelid(vec3 color, vec2 p, vec2 eye, vec2 lid) {
        vec2 d = p - eye;
        float weight = blink * (1. - smoothstep(.58,1.,length(d / vec2(19.,12.))));
        if (weight <= 0.) return color;
        vec3 shut = texture2D(closed, uv((lid + d) / size)).rgb;
        return mix(color, shut, weight);
      }

      vec4 subject(Cutout art, vec2 p) {
        // Register the skull without shifting the shoulders off the frame.
        p = (p - vec2(.5,.90)) / breath + vec2(.5,.90);
        p.x += .018 * parallax;
        p += art.anchor * (1. - smoothstep(.47, .92, p.y));
        vec3 rgb = texture2D(art.photo, uv(p)).rgb;
        if (blink > 0.) {
          rgb = eyelid(rgb, p*size, art.eyes.xy, vec2(108.,195.));
          rgb = eyelid(rgb, p*size, art.eyes.zw, vec2(166.,197.));
        }
        float alpha = texture2D(art.mask, uv(p)).r;
        return vec4(rgb * alpha, alpha);
      }

      void main() {
        vec2 top = vec2(vUv.x - .5, max(0., (vUv.y - .706) * 1.7));
        float edge = min(.5 - length(top), vUv.y * 1.7);
        if (edge < 0.) discard;
        vec2 p = uv(vUv);
        #ifdef LAYERED
        vec3 image;
        if (plainPhoto) {
          image = texture2D(current.photo, vUv).rgb;
        } else {
          vec3 back = texture2D(glass, (vUv-.5)*.81 + .5 - vec2(.085*parallax,0.)).rgb;
          vec4 face = subject(current, p);
          if (blend < 1.) face = mix(subject(previous, p), face, blend);
          image = face.rgb + back * (1.-face.a);
          vec2 front = (vUv-.5)*.84 + .5 + vec2(.068*parallax,drift);
          image += vec3(.24,.158,.073) * texture2D(veil, front).r;
        }
        #else
        // Preserve the JPG aspect ratio and trim borders on the wider source plates.
        vec2 coords = (vUv - vec2(.5,.1)) / breath;
        vec3 image = texture2D(current.photo, coords * current.anchor + vec2(.5,.1)).rgb;
        if (blend < 1.) {
          vec3 before = texture2D(previous.photo, coords * previous.anchor + vec2(.5,.1)).rgb;
          image = mix(before, image, blend);
        }
        #endif
        gl_FragColor = vec4(mix(vec3(.64,.41,.14), image, smoothstep(.006,.01,edge)), 1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  const textures = new Map();
  const loader = new THREE.TextureLoader();
  async function load(path, color = false) {
    const texture = await loader.loadAsync(path);
    if (color) texture.colorSpace = THREE.SRGBColorSpace;
    // Let Three upload only visible textures when the scene is drawn.
    return texture;
  }
  let requested = 'calm';
  let current = null;
  let start = 0;
  const pending = new Set();
  let failed = false;
  function display() {
    const key = textures.has(requested) ? requested : textures.has('calm') ? 'calm' : current;
    if (!key) return;
    const next = textures.get(key);
    const flat = layered && !(uniforms.glass.value && uniforms.veil.value && next.mask);
    if (current === key && uniforms.plainPhoto.value === flat) return;
    const fade = current && !flat && !uniforms.plainPhoto.value;
    uniforms.plainPhoto.value = flat;
    uniforms.previous.value = fade ? uniforms.current.value : next;
    uniforms.current.value = next;
    uniforms.blend.value = fade ? 0 : 1;
    start = performance.now();
    current = key;
  }

  async function loadFace(key) {
    if (textures.has(key) || pending.has(key)) return;
    pending.add(key);
    try {
      const photo = new THREE.Texture(await loadPortrait(key, id));
      photo.colorSpace = THREE.SRGBColorSpace;
      photo.needsUpdate = true;
      const aspect = photo.image.width / photo.image.height;
      const inset = aspect > .65 ? .95 : .978;
      const face = { ...layer(), photo,
        anchor: new THREE.Vector2(inset * Math.min(1, (1.42 / 2.4) / aspect), inset) };
      if (layered) {
        const [x, y, ...eyes] = landmarks[key];
        face.anchor.set((x-164)/300, (y-46)/504);
        face.eyes = new THREE.Vector4(...eyes);
        if (key === 'thinking') uniforms.closed.value = photo;
      }
      textures.set(key, face);
      display(); // The photo is usable before any optional texture arrives.
      if (layered) {
        face.mask = await load(LAYERS + key + '.png');
        display();
      }
    } catch {
      if (key === 'calm' && !textures.has(key)) failed = true;
    } finally {
      pending.delete(key);
    }
  }
  let blinkAfter = Infinity;
  function preload() {
    if (navigator.connection?.saveData || ['slow-2g', '2g'].includes(navigator.connection?.effectiveType)) return;
    // The fixed opening uses this expression. Other faces load on demand.
    loadFace('questioning');
    // The thinking face also supplies the blink texture. Keep it off the
    // landing page and wait until the walk or conversation has finished.
    if (layered) blinkAfter = performance.now() + 5000;
  }
  function change(emotion) {
    requested = emotions.includes(emotion) ? emotion : 'calm';
    loadFace(requested);
    display();
  }
  loadFace('calm');
  if (layered) {
    for (const name of ['glass', 'veil']) {
      load(LAYERS + name + '.png', name === 'glass').then(texture => {
        uniforms[name].value = texture;
        display();
      }).catch(() => { /* Keep the flat photo if an optional layer fails. */ });
    }
  }

  const delay = () => 3000 + Math.random() * 3000;
  let nextBlink = performance.now() + delay();
  function update(yaw) {
    const now = performance.now();
    if (now > blinkAfter && textures.has('questioning') && !document.hidden) {
      blinkAfter = Infinity;
      loadFace('thinking');
    }
    const elapsed = now - nextBlink;
    if (elapsed >= 175) nextBlink += delay();
    uniforms.blink.value = !layered || uniforms.plainPhoto.value || !uniforms.closed.value || elapsed < 0 || elapsed >= 175 || current === 'thinking'
      ? 0 : Math.min(1, elapsed / 55, (175 - elapsed) / 78);
    uniforms.breath.value = 1 + .005 * Math.sin(now * .00152);
    uniforms.parallax.value = Math.sin(yaw);
    uniforms.drift.value = .014 * Math.sin(now * .00053);
    if (uniforms.blend.value < 1) {
      uniforms.blend.value = Math.min(1, (now - start) / FADE_MS);
    }
    return !!current;
  }
  function status() {
    return {
      failed, flat: uniforms.plainPhoto.value, loaded: current ? textures.size : 0, emotion: current, blend: uniforms.blend.value,
      blink: uniforms.blink.value, breath: uniforms.breath.value, parallax: uniforms.parallax.value,
    };
  }
  return { material, update, change, status, preload, get failed() { return failed; } };
}
