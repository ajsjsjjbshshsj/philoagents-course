import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { cinema, LIGHT_LAYER } from './cinemaConfig';
import { focusPass } from './distanceFocus';

// The small light buffer contains only the stained glass and shafts. The
// architecture and portrait write black so light cannot shine through them.
function selectiveBloom(renderer, scene, camera, options) {
  const lights = new EffectComposer(renderer);
  lights.renderToScreen = false;
  lights.setPixelRatio(1);
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1));
  lights.addPass(new RenderPass(scene, camera));
  lights.addPass(bloom);
  const black = new THREE.MeshBasicMaterial({ color: 0, fog: false, side: THREE.DoubleSide });
  const dark = new THREE.Color(0);
  const occluders = new Map();
  return {
    dispose() {
      bloom.dispose();
      lights.dispose();
      black.dispose();
    },
    resize(w, h) {
      lights.setSize(Math.ceil(w * options.scale), Math.ceil(h * options.scale));
    },
    render() {
      const background = scene.background;
      const mask = camera.layers.mask;
      const shadows = renderer.shadowMap.needsUpdate;
      try {
        renderer.shadowMap.needsUpdate = false;
        scene.background = dark;
        camera.layers.set(LIGHT_LAYER);
        scene.traverseVisible(mesh => {
          if (mesh.isMesh && camera.layers.test(mesh.layers) && !mesh.userData.emitLight) {
            occluders.set(mesh, mesh.material);
            mesh.material = black;
          }
        });
        const { strength, radius, threshold } = options;
        Object.assign(bloom, { strength, radius, threshold });
        lights.render();
        // Extract just the blurred mips, without adding the source image twice.
        return bloom.renderTargetsHorizontal[0].texture;
      } finally {
        for (const [mesh, material] of occluders) mesh.material = material;
        occluders.clear();
        camera.layers.mask = mask;
        scene.background = background;
        renderer.shadowMap.needsUpdate = shadows;
      }
    },
  };
}

function finishPass() {
  return new ShaderPass({
    uniforms: {
      tDiffuse: { value: null }, glow: { value: null }, hasGlow: { value: false },
      warmth: { value: 0 }, vignette: { value: 0 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0., 1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      uniform sampler2D tDiffuse, glow;
      uniform bool hasGlow;
      uniform float warmth, vignette;
      void main() {
        vec3 c = texture2D(tDiffuse, vUv).rgb;
        if (hasGlow) c += texture2D(glow, vUv).rgb;
        // Warm the lit stone while keeping the blacks neutral.
        float mid = smoothstep(.015, .27, dot(c, vec3(.21,.72,.07)));
        c *= 1. + warmth * vec3(.28,.065,-.27) * (.38 + .62 * mid);
        vec2 p = 2. * vUv - 1.;
        c *= 1. - vignette * smoothstep(.32, 2., dot(p,p));
        gl_FragColor = vec4(c, 1.);
      }`,
  });
}

export function createCinema(renderer, scene, camera, profile) {
  const query = new URLSearchParams(location.search);
  const canRender = renderer.extensions.has('EXT_color_buffer_float');
  const settings = structuredClone(cinema);
  settings.enabled = canRender && profile.post;
  settings.focus.enabled = !!profile.focus;
  // Bloom draws the entire hall a second time. Skip it on CPU renderers.
  if (profile.software) settings.bloom.enabled = false;
  for (const key of ['bloom', 'focus', 'grade']) {
    if (query.get(key) === '0') settings[key].enabled = false;
  }
  if (!settings.enabled) return { settings, resize() {}, dispose() {}, draw: () => renderer.render(scene, camera) };

  const target = new THREE.WebGLRenderTarget(1, 1, {
    type: THREE.HalfFloatType, depthTexture: new THREE.DepthTexture(1, 1), samples: profile.software ? 0 : 2,
  });
  const composer = new EffectComposer(renderer, target);
  // Three's cloned DepthTexture shares its Source with the original. Without
  // MSAA that can bind the sampled depth as the destination's own attachment.
  // The two composer buffers alternate, so allocate independent depth storage.
  composer.renderTarget2.depthTexture = new THREE.DepthTexture(1, 1);
  composer.setPixelRatio(1);
  const lights = settings.bloom.enabled ? selectiveBloom(renderer, scene, camera, settings.bloom) : null;
  const focus = focusPass(camera);
  const finish = finishPass();
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(focus);
  composer.addPass(finish);
  composer.addPass(new OutputPass());
  const size = new THREE.Vector2();
  const origin = new THREE.Vector3();
  return {
    settings,
    dispose() {
      lights?.dispose();
      for (const pass of composer.passes) pass.dispose?.();
      composer.dispose();
    },
    resize() {
      renderer.getDrawingBufferSize(size);
      composer.setSize(size.x, size.y);
      lights?.resize(size.x, size.y);
      focus.uniforms.size.value.copy(size);
    },
    draw(subject) {
      if (!settings.enabled) return renderer.render(scene, camera);
      const { bloom, grade, focus: lens } = settings;
      const u = finish.uniforms;
      u.hasGlow.value = bloom.enabled;
      u.glow.value = bloom.enabled ? lights.render() : null;
      u.warmth.value = grade.enabled ? grade.warmth : 0;
      u.vignette.value = grade.enabled ? grade.vignette : 0;
      focus.enabled = lens.enabled;
      if (focus.enabled) {
        camera.updateMatrixWorld();
        origin.copy(subject).setY(1.7).applyMatrix4(camera.matrixWorldInverse);
        focus.uniforms.distanceZ.value = origin.z < 0 ? -origin.z : lens.fallback;
        focus.uniforms.range.value = lens.range;
        focus.uniforms.radius.value = lens.radius;
        focus.uniforms.depthMap.value = composer.readBuffer.depthTexture;
      }
      composer.render();
    },
  };
}
