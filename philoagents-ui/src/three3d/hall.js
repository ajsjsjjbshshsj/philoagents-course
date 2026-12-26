import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { LIGHT_LAYER } from './cinemaConfig';
import { column } from './scene';
import { marble, glass, pavement, caustic } from './hallTextures';

// Integrate the blurred reflection of the two window banks on rough stone.
// The virtual ray hits the side wall, so the glints shift with the viewer.
function stoneFloor(stone) {
  const normalMap = stone.normalMap.clone();
  const roughnessMap = stone.roughnessMap.clone();
  normalMap.repeat.set(12, 20);
  roughnessMap.repeat.copy(normalMap.repeat);
  const material = new THREE.MeshStandardMaterial({
    map: pavement(stone.map), normalMap, roughnessMap,
    normalScale: new THREE.Vector2(.56, .56), roughness: .98, color: 0xbfb9b2, metalness: .015,
  });
  material.onBeforeCompile = shader => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
      vec3 ray = inverseTransformDirection(-vViewPosition, viewMatrix);
      vec3 point = cameraPosition + ray * length(vViewPosition);
      float s = ray.x > 0.0 ? 1. : -1.;
      float t = (6.*s - point.x) / (ray.x + s * .001);
      vec2 hit = vec2(-t * ray.y, point.z + ray.z * t);
      float center = abs(mod(hit.y - 7., 4.) - 2.);
      float pane = (1. - smoothstep(.2, 1.9, center)) *
        smoothstep(.25, 1.75, hit.x) * (1. - smoothstep(4., 7., hit.x));
      float fade = smoothstep(6.9, 9., hit.y) * (1. - smoothstep(25., 27.1, hit.y));
      outgoingLight += vec3(.8,.82,.88) * pane * fade * (.034 + .058 * pow(max(0.,1.+ray.y), 3.));
      #include <opaque_fragment>
    `);
  };
  return material;
}

const bays = [9, 13, 17, 21, 25];
const sides = [-1, 1];

// Keep the entrances and collision footprint stable when swapping in a glTF hall.
export function buildHall(scene, colliders, modelUrl, renderer) {
  const stone = marble();
  const structure = new THREE.Group();
  const trim = new THREE.MeshStandardMaterial({ color: 0xe1dacf, ...stone, vertexColors: true, roughness: .9 });
  const wall = new THREE.MeshStandardMaterial({ color: 0xbcb4ab, ...stone, roughness: .97 });
  const windowMat = new THREE.MeshBasicMaterial({
    map: glass(), alphaTest: .5, side: THREE.DoubleSide, color: new THREE.Color(1.65, 1.5, 1.4),
  });
  const batches = new Map();
  function add(geo, mat, x, y, z) {
    if (!batches.has(mat)) batches.set(mat, []);
    if (mat !== windowMat) {
      const { uv } = geo.attributes;
      const { width, height, depth } = geo.parameters || {};
      const repeatX = width ? Math.max(width, depth) / 2.8 : 1;
      const repeatY = height ? height / 2.8 : 1;
      for (let i = 0; i < uv.count; i++) {
        uv.setXY(i, uv.getX(i) * repeatX, uv.getY(i) * repeatY);
      }
    }
    if (mat === trim) {
      const pos = geo.attributes.position;
      const colors = [];
      for (let i = 0; i < pos.count; i++) {
        const nx = pos.getX(i);
        const nz = pos.getZ(i);
        const flute = geo.parameters?.radialSegments === 128 ?
          .79 + .21 * Math.cos(Math.atan2(nx, nz) * 16) : 1;
        const occlusion = Math.min(1, .55 + (y + pos.getY(i)) * .42);
        const v = flute * occlusion;
        colors.push(v, v, v);
      }
      geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    }
    batches.get(mat).push(geo.translate(x, y, z));
  }
  function block(w, h, d, x, y, z, mat = wall) {
    add(new THREE.BoxGeometry(w, h, d), mat, x, y, z);
  }
  function arch(x, y, z, dx, dz, rise, r) {
    for (const s of sides) {
      const curve = new THREE.QuadraticBezierCurve3(
        new THREE.Vector3(s * dx, 0, s * dz),
        new THREE.Vector3(s * dx, rise * .64, s * dz),
        new THREE.Vector3(0, rise, 0),
      );
      add(new THREE.TubeGeometry(curve, 16, r, 8), trim, x, y, z);
    }
  }

  const shaft = column(5.35, true);
  shaft.updateMatrixWorld(true);
  for (const side of sides) {
    const x = 6 * side;
    for (const z of [7, 11, 15, 19, 23, 27]) {
      const cx = side * 3.48;
      shaft.children.forEach(part => {
        add(part.geometry.clone().applyMatrix4(part.matrixWorld).scale(1.25, 1, 1.25), trim, cx, 0, z);
      });
      colliders.push({ x: cx, z, r: .94 });
      block(.6, 8.7, 2.1, x, 4.35, z);
      block(.82, 6, .54, x, 3, z, trim);
      arch(side * 4.74, 5.3, z, 1.26, 0, 1.66, .11);
    }
    for (const z of bays) {
      add(new THREE.PlaneGeometry(2, 5.1).rotateY(-side * Math.PI / 2), windowMat, x, 3.76, z);
      block(.65, 1.25, 2, x, .625, z);
      block(.88, .13, 2.3, x, 1.2, z, trim);
      block(.65, 2.4, 2, x, 7.5, z);
      arch(side * 5.7, 5.02, z, 0, .99, 1.31, .14);
      for (const s of sides) {
        block(.29, 3.9, .17, side * 5.69, 3.15, z + s, trim);
        const wedge = new THREE.BoxGeometry(.52, 1.6, 1.3).rotateX(s * .73);
        add(wedge, wall, x, 6.37, z + s * 1.02);
      }
      arch(side * 3.48, 5.3, z, 0, 2, 1.92, .15);
      arch(0, 5.34, z, side * 3.48, 2, 3.04, .085);
    }
    block(.76, .32, 20, x, .16, 17, trim);
    block(.85, .14, 20, x, .38, 17, trim);
    block(.82, .28, 20, x, 6.85, 17, trim);
    block(.85, .24, 20, side * 3.48, 7.42, 17, trim);
  }
  for (const z of [7, 11, 15, 19, 23, 27]) {
    arch(0, 5.35, z, 3.48, 0, 3.04, .18);
  }
  for (const z of [7, 27]) {
    for (const side of sides) {
      block(4.45, 8.6, .38, 3.87 * side, 4.3, z);
      block(.28, 3.15, .74, 1.69 * side, 1.57, z, trim);
    }
    block(3.4, 4.04, .45, 0, 6.58, z);
    arch(0, 3.12, z, 1.65, 0, 1.64, .18);
    for (const side of sides) {
      add(new THREE.BoxGeometry(1.95, 2.9, .4).rotateZ(side * .72), wall, side * 1.73, 5.05, z);
    }
  }
  // The north bay terminates in paired lancets. Its recessed backing hides the sky.
  block(3.7, 5, .28, 0, 2.5, 6.72);
  for (const side of sides) {
    add(new THREE.PlaneGeometry(1.46, 3.24), windowMat, side * .76, 2.12, 7.01);
    arch(side * .76, 2.94, 7.1, .74, 0, .84, .08);
  }
  block(.13, 3.55, .34, 0, 1.88, 7.07, trim);
  block(3.44, .52, .78, 0, .26, 7.04, trim);
  block(3.5, .09, .9, 0, .54, 7.04, trim);
  block(12.6, .35, 20.6, 0, 8.64, 17);
  for (const [material, geometry] of batches) {
    const mesh = new THREE.Mesh(mergeGeometries(geometry), material);
    mesh.castShadow = mesh.receiveShadow = material !== windowMat;
    mesh.layers.enable(LIGHT_LAYER);
    mesh.userData.emitLight = material === windowMat;
    structure.add(mesh);
  }
  scene.add(structure);
  if (modelUrl) {
    import('three/examples/jsm/loaders/GLTFLoader.js').then(({ GLTFLoader }) =>
      new GLTFLoader().loadAsync(modelUrl)
    ).then(({ scene: model }) => {
      model.traverse(child => {
        if (child.isMesh) child.castShadow = child.receiveShadow = true;
      });
      scene.add(model);
      scene.remove(structure);
      renderer.shadowMap.needsUpdate = true;
    }).catch(error => console.warn('保留几何体大厅', error));
  }

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(12.2, 20.45),
    stoneFloor(stone));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, .038, 17);
  floor.receiveShadow = true;
  floor.layers.enable(LIGHT_LAYER);
  scene.add(floor);

  const updateLight = addWindowLight(scene);
  return {
    stone,
    update: updateLight,
    collide(pos) {
      if (pos.z > 6.5 && pos.z < 27.5 && Math.abs(pos.x) > 5.35 && Math.abs(pos.x) < 6.7) {
        pos.x = Math.sign(pos.x) * (Math.abs(pos.x) < 6 ? 5.35 : 6.7);
      }
      for (const z of [7, 27]) {
        if ((z === 7 || Math.abs(pos.x) > 1.31) && Math.abs(pos.x) < 6.65 && Math.abs(pos.z - z) < .74) {
          pos.z = z + (pos.z < z ? -.74 : .74);
        }
      }
    },
  };
}

function addWindowLight(scene) {
  const shafts = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    uniforms: { strength: { value: 1 } },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        vec3 p = vec3(position.x, position.y - .54 * position.x, -.217 * position.x);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      uniform float strength;
      void main() {
        float y = vUv.y;
        float bands = .36 + .19 * sin(33.*y) + .12 * sin(73.*y) + .07 * cos(152.*y);
        float falloff = pow(max(0., sin(3.14159*y)), 1.55) * pow(max(0., 1. - vUv.x), 1.4);
        vec3 tint = mix(vec3(.55,.74,1.), vec3(1.,.78,.49), smoothstep(.28,.75,y));
        gl_FragColor = vec4(tint, strength * bands * falloff * .29);
      }`,
  });
  const glow = new THREE.MeshBasicMaterial({
    map: caustic(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
  });
  for (const z of bays) {
    const beam = new THREE.Mesh(new THREE.PlaneGeometry(11.6, 4.8), shafts);
    beam.position.set(0, .6, z - 1.3);
    beam.layers.enable(LIGHT_LAYER);
    beam.userData.emitLight = true;
    scene.add(beam);
    const patch = new THREE.Mesh(new THREE.PlaneGeometry(9, 2.6), glow);
    patch.rotation.set(-Math.PI / 2, .214, 0, 'YXZ');
    patch.position.set(.55, .043, z - 1.43);
    scene.add(patch);
  }
  const dust = new THREE.BufferGeometry();
  const positions = [];
  for (let i = 0; i < 920; i++) {
    const x = Math.random() * 9 - 5.5;
    positions.push(x, .65 - .54 * x + (Math.random() - .5) * 2.9,
      bays[i % bays.length] - .217 * (6 + x) + Math.random() - .5);
  }
  dust.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  const motes = new THREE.Points(dust, new THREE.PointsMaterial({
    size: .018, color: 0xffe4ae, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  }));
  scene.add(motes);
  return (t, daylight) => {
    shafts.uniforms.strength.value = daylight;
    glow.opacity = .15 * daylight;
    motes.material.opacity = .28 * daylight;
    motes.position.set(.11 * Math.cos(.4 * t), .18 * Math.sin(.34 * t), .09 * Math.sin(.22 * t));
  };
}
