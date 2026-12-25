import * as THREE from 'three';

// Blur only distant fragments. DOM dialogue and the near portrait stay sharp.
export function distanceFocus(renderer, camera) {
  const target = new THREE.WebGLRenderTarget(1, 1, {
    type: renderer.extensions.has('EXT_color_buffer_float') ? THREE.HalfFloatType : THREE.UnsignedByteType,
    depthTexture: new THREE.DepthTexture(1, 1),
    samples: 2,
  });
  const screen = new THREE.Scene();
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const size = new THREE.Vector2();
  const material = new THREE.ShaderMaterial({
    uniforms: {
      image: { value: target.texture },
      depthMap: { value: target.depthTexture },
      clipping: { value: new THREE.Vector2(camera.near, camera.far) },
      size: { value: size },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0., 1.);
      }`,
    fragmentShader: `
      varying vec2 vUv;
      uniform sampler2D image, depthMap;
      uniform vec2 clipping, size;
      void main() {
        float depth = texture2D(depthMap, vUv).x;
        float distanceZ = clipping.x * clipping.y / mix(clipping.y, clipping.x, depth);
        vec2 radius = smoothstep(7., 19., distanceZ) * vec2(size.y / size.x, 1.) * .0027;
        vec2 a = radius * vec2(.92, .38);
        vec2 b = radius * vec2(-.38, .92);
        gl_FragColor = texture2D(image, vUv) * .2 +
          (texture2D(image, vUv + a) + texture2D(image, vUv - a) +
           texture2D(image, vUv + b) + texture2D(image, vUv - b)) * .2;
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  screen.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material));
  return scene => {
    renderer.getDrawingBufferSize(size);
    target.setSize(size.x, size.y);
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    renderer.render(screen, ortho);
  };
}
