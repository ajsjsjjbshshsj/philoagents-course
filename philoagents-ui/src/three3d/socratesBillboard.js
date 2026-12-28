import * as THREE from 'three';
import { nameSprite } from './scene';
import { LIGHT_LAYER } from './cinemaConfig';
import { portraitSurface } from './portraitSurface';

export function createBillboard(data, renderer, stone) {
  const group = new THREE.Group();
  group.position.set(data.pos[0], 0, data.pos[1]);
  const surface = portraitSurface(renderer, data.id);
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(1.42, 2.4), surface.material);
  // The plinth is aligned with the portrait and seated on the paving at y=.038.
  const base = new THREE.MeshStandardMaterial({ ...stone, color: 0xbba88a, roughness: .92 });
  let level = .038;
  for (const [width, height, depth] of [[1.71, .065, .65], [1.57, .1, .5], [1.64, .044, .55]]) {
    const step = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), base);
    step.position.y = level + height / 2;
    step.receiveShadow = true;
    step.layers.enable(LIGHT_LAYER);
    step.userData.philosopherId = data.id;
    group.add(step);
    level += height;
  }
  plane.position.y = level + 1.2;
  plane.visible = false;
  plane.userData.philosopherId = data.id;
  plane.layers.enable(LIGHT_LAYER);
  group.add(plane);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(2.85, 1.55), new THREE.ShaderMaterial({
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
        gl_FragColor = vec4(.035,.02,.012,.93 * (1. - smoothstep(0.,.21,length(max(abs(vUv-.5)-vec2(.265,.17),0.)))));
      }`,
  }));
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = .048;
  shadow.renderOrder = 2;
  group.add(shadow);

  let placeholder;
  function update(player) {
    group.rotation.y = Math.atan2(player.x - group.position.x, player.z - group.position.z);
    plane.visible = surface.update(group.rotation.y);
    if (!plane.visible && surface.failed && !placeholder) {
      placeholder = nameSprite(data.zh, '点击交谈');
      placeholder.position.y = 1.55;
      placeholder.userData.philosopherId = data.id;
      group.add(placeholder);
    }
    if (placeholder) placeholder.visible = !plane.visible;
  }
  function status() {
    return {
      ...surface.status(),
      rotation: group.rotation.toArray().slice(0, 3), position: group.position.toArray(),
    };
  }
  return { group, preload: surface.preload, change: surface.change, update, status };
}
