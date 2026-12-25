import * as THREE from 'three';
import { emotions, portraitURL } from '../classes/SocratesPortrait.js';

const FADE_MS = 200;

// A single upright plane avoids depth fighting or a transparent gap between two planes.
export function createSocrates(data, renderer) {
  const group = new THREE.Group();
  group.position.set(data.pos[0], 0, data.pos[1]);
  const uniforms = { previous: { value: null }, current: { value: null }, blend: { value: 1 } };
  const material = new THREE.ShaderMaterial({
    uniforms, toneMapped: false,
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      uniform sampler2D previous, current;
      uniform float blend;
      void main() {
        vec2 top = vec2(vUv.x - .5, max(0., (vUv.y - .706) * 1.7));
        float edge = min(.5 - length(top), vUv.y * 1.7);
        if (edge < .0) discard;
        vec4 image = mix(texture2D(previous,vUv), texture2D(current,vUv), blend);
        gl_FragColor = mix(vec4(.64,.41,.14,1.),image,smoothstep(.006,.01,edge));
        #include <colorspace_fragment>
      }`,
  });
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(1.42, 2.4), material);
  plane.position.y = 1.24;
  plane.visible = false;
  plane.userData.philosopherId = data.id;
  group.add(plane);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(2.35, 1.25), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      void main() {
        gl_FragColor = vec4(.035,.02,.012,.83 * (1. - smoothstep(.15,.5,length(vUv - .5))));
      }`,
  }));
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = .055;
  shadow.renderOrder = 2;
  group.add(shadow);

  const textures = new Map();
  const loader = new THREE.TextureLoader();
  let requested = 'calm';
  let current = null;
  let start = 0;
  function change(emotion) {
    requested = emotions.includes(emotion) ? emotion : 'calm';
    const next = textures.get(requested);
    if (!next || current === requested) return;
    uniforms.previous.value = uniforms.current.value || next;
    uniforms.current.value = next;
    uniforms.blend.value = current ? 0 : 1;
    start = performance.now();
    current = requested;
    plane.visible = true;
  }
  for (const key of emotions) {
    loader.load(portraitURL(key), texture => {
      texture.colorSpace = THREE.SRGBColorSpace;
      renderer.initTexture(texture);
      textures.set(key, texture);
      if (key === requested) change(key);
    }, undefined, () => console.error('立绘加载失败', key));
  }
  function update(player) {
    group.rotation.y = Math.atan2(player.x - group.position.x, player.z - group.position.z);
    if (uniforms.blend.value < 1) {
      uniforms.blend.value = Math.min(1, (performance.now() - start) / FADE_MS);
    }
  }
  function status() {
    return {
      loaded: textures.size, emotion: current, blend: uniforms.blend.value,
      rotation: group.rotation.toArray().slice(0, 3), position: group.position.toArray(),
    };
  }
  return { group, change, update, status };
}
