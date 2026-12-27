import * as THREE from 'three';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';

// A rear-only circle of confusion keeps the foreground and the billboard sharp.
export function focusPass(camera) {
  return new ShaderPass({
    uniforms: {
      tDiffuse: { value: null }, depthMap: { value: null },
      clipping: { value: new THREE.Vector2(camera.near, camera.far) },
      size: { value: new THREE.Vector2() },
      distanceZ: { value: 0 }, range: { value: 0 }, radius: { value: 0 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0., 1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      uniform sampler2D tDiffuse, depthMap;
      uniform vec2 clipping, size;
      uniform float distanceZ, range, radius;
      void main() {
        float depth = texture2D(depthMap, vUv).x;
        float z = clipping.x * clipping.y / mix(clipping.y, clipping.x, depth);
        vec2 stepUV = smoothstep(.75, range, z - distanceZ) * radius * size.y / (1080. * size);
        vec4 center = texture2D(tDiffuse, vUv);
        if (stepUV.y < .1 / size.y) { gl_FragColor = center; return; }
        vec3 sum = center.rgb * 2.;
        for (int i = 0; i < 12; ++i) {
          float a = float(i) * 2.39996;
          vec2 disc = vec2(cos(a), sin(a)) * sqrt((float(i) + .5) / 12.);
          sum += texture2D(tDiffuse, vUv + disc * stepUV).rgb;
        }
        gl_FragColor = vec4(sum / 14., 1.);
      }`,
  });
}
