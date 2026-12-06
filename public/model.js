// Clio's housing: the STL from the CAD export, drawn with three.js.
// The two eye screens are the dashboard's live eyes (HTML placed in the window recesses) and the three
// camera holes are filled with black. Drag to turn the device; one second after letting go it glides back.
(() => {
  const T = window.ClioThree;
  const RESET_DELAY_MS = 1000;
  const HOME = { x: 0.13, y: -0.5 };
  const FOV = 30;
  // Millimetres in the CAD frame: width +-95, height 0..165 (z), the front face at y = 0.
  const CENTER = { x: 0, y: 52.5, z: 82.5 };
  const SCREEN = { z: 80, centers: [-47.5, 47.5], width: 37, height: 36 };
  const CAMERAS = { z: 119.2, xs: [-37.5, 0, 37.5], radius: 5.3 };
  const PIXELS = 10; // HTML pixels per millimetre for the eyes

  // The engraved logos on the sides sit 0.6 mm below the surface at |x| = 95, the nose 0.6 mm behind the
  // front at y = 0. Painting those faces black makes the engravings readable.
  function colourEngravings(loaded) {
    const position = loaded.getAttribute('position');
    const colors = new Float32Array(position.count * 3).fill(0.96);
    const dark = 0.07;
    for (let first = 0; first < position.count; first += 3) {
      let engraved = false;
      const xs = [];
      const ys = [];
      const zs = [];
      for (let corner = 0; corner < 3; corner += 1) {
        xs.push(position.getX(first + corner));
        ys.push(position.getY(first + corner));
        zs.push(position.getZ(first + corner));
      }
      const cx = (xs[0] + xs[1] + xs[2]) / 3;
      const cy = (ys[0] + ys[1] + ys[2]) / 3;
      const cz = (zs[0] + zs[1] + zs[2]) / 3;
      const side = Math.abs(cx) > 93 && cy > 3 && cy < 104 && cz > 22 && cz < 119
        && xs.every((x) => Math.abs(x) >= 94.35 && Math.abs(x) <= 95.01)
        && xs.some((x) => Math.abs(x) <= 94.45);
      const nose = Math.abs(cx) < 8 && cz > 36 && cz < 49
        && ys.every((y) => y >= -0.01 && y <= 0.61) && ys.some((y) => y >= 0.5);
      engraved = side || nose;
      if (engraved) for (let index = first * 3; index < (first + 3) * 3; index += 1) colors[index] = dark;
    }
    loaded.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  }

  let geometry;
  let loading;
  function loadHousing() {
    return loading ??= new Promise((resolve, reject) => {
      new T.STLLoader().load('/clio-gehaeuse.stl?v=2', (loaded) => {
        colourEngravings(loaded);
        // CAD is Z-up with the front at y = 0; the scene is Y-up with the front facing +z.
        loaded.rotateX(-Math.PI / 2);
        loaded.translate(-CENTER.x, -CENTER.z, CENTER.y);
        geometry = T.toCreasedNormals(loaded, (35 * Math.PI) / 180);
        resolve(geometry);
      }, undefined, reject);
    });
  }

  function eyes() {
    const face = document.createElement('div');
    face.className = 'face model-face';
    face.dataset.face = '';
    face.dataset.art = 'cat';
    face.setAttribute('aria-hidden', 'true');
    const [left, right] = SCREEN.centers;
    const size = { width: SCREEN.width * PIXELS, height: SCREEN.height * PIXELS };
    const total = (right - left + SCREEN.width) * PIXELS + 80;
    face.style.width = `${total}px`;
    face.style.height = `${size.height + 40}px`;
    for (const center of SCREEN.centers) {
      const screen = document.createElement('i');
      Object.assign(screen.style, {
        left: `${total / 2 + center * PIXELS - size.width / 2}px`, top: '20px',
        width: `${size.width}px`, height: `${size.height}px`,
      });
      face.append(screen);
    }
    return face;
  }

  window.buildClioModel = function buildClioModel(stage, fixed = false) {
    let renderer;
    try {
      renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      const face = document.createElement('span');
      face.className = 'face model-fallback';
      face.dataset.face = '';
      face.dataset.art = 'cat';
      face.dataset.eyePhase = 'attentive';
      face.dataset.active = 'on';
      face.setAttribute('aria-hidden', 'true');
      face.append(document.createElement('i'), document.createElement('i'));
      stage.append(face);
      return fixed ? null : face;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = T.SRGBColorSpace;
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.domElement.className = 'model-canvas';
    const overlay = new T.CSS3DRenderer();
    overlay.domElement.className = 'model-overlay';
    stage.append(renderer.domElement, overlay.domElement);
    if (!fixed) stage.insertAdjacentHTML('beforeend', '<p class="model-hint" aria-hidden="true">Drag to turn</p>');

    const scene = new T.Scene();
    const cssScene = new T.Scene();
    const camera = new T.PerspectiveCamera(FOV, 1, 10, 3000);
    scene.add(new T.HemisphereLight(0xffffff, 0xb9b3a3, 1.6));
    const key = new T.DirectionalLight(0xffffff, 2.4);
    key.position.set(-160, 260, 320);
    const rim = new T.DirectionalLight(0xfff3dd, 0.9);
    rim.position.set(260, 80, -200);
    scene.add(key, rim);

    const pivot = new T.Group();
    const cssPivot = new T.Group();
    scene.add(pivot);
    cssScene.add(cssPivot);

    const face = eyes();
    const eyesObject = new T.CSS3DObject(face);
    eyesObject.scale.setScalar(1 / PIXELS);
    eyesObject.position.set(0, SCREEN.z - CENTER.z, CENTER.y - 0.7);
    cssPivot.add(eyesObject);

    const black = new T.MeshStandardMaterial({ color: 0x0b0b0c, roughness: 0.25, metalness: 0.2 });
    const addCameras = () => {
      for (const x of CAMERAS.xs) {
        const lens = new T.Mesh(new T.CylinderGeometry(CAMERAS.radius, CAMERAS.radius, 1.2, 32), black);
        lens.rotation.x = Math.PI / 2;
        lens.position.set(x, CAMERAS.z - CENTER.z, CENTER.y - 0.35);
        pivot.add(lens);
      }
    };

    const white = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.55, metalness: 0 });
    loadHousing().then((loaded) => {
      pivot.add(new T.Mesh(loaded, white));
      addCameras();
      dirty = true;
    }).catch(() => { stage.dataset.failed = 'true'; });

    let rotation = { ...HOME };
    let drag;
    let releasedAt = 0;
    let dirty = true;
    let last = performance.now();
    let distance = 560;

    const fit = () => {
      const { width, height } = stage.getBoundingClientRect();
      if (!width || !height) return;
      renderer.setSize(width, height);
      overlay.setSize(width, height);
      camera.aspect = width / height;
      const half = Math.tan((FOV * Math.PI) / 360);
      distance = Math.max(190 * (fixed ? 1.08 : 1.3) / (2 * half * camera.aspect), 175 * (fixed ? 1.08 : 1.3) / (2 * half)) + 50;
      camera.position.set(0, 0, distance);
      camera.updateProjectionMatrix();
      dirty = true;
    };
    new ResizeObserver(fit).observe(stage);
    fit();

    if (!fixed) {
    stage.addEventListener('pointerdown', (event) => {
      drag = { x: event.clientX, y: event.clientY };
      stage.setPointerCapture?.(event.pointerId);
      stage.dataset.dragging = 'true';
    });
    stage.addEventListener('pointermove', (event) => {
      if (!drag) return;
      rotation = {
        x: Math.max(-0.7, Math.min(0.7, rotation.x + (event.clientY - drag.y) * 0.008)),
        y: rotation.y + (event.clientX - drag.x) * 0.01,
      };
      drag = { x: event.clientX, y: event.clientY };
      dirty = true;
    });
    const release = () => {
      if (!drag) return;
      drag = undefined;
      releasedAt = performance.now();
      delete stage.dataset.dragging;
    };
    stage.addEventListener('pointerup', release);
    stage.addEventListener('pointercancel', release);
    }

    const normal = new T.Vector3();
    const toCamera = new T.Vector3();
    const eyePosition = new T.Vector3();
    const frame = (now) => {
      requestAnimationFrame(frame);
      const seconds = Math.min(0.1, (now - last) / 1000);
      last = now;
      if (document.hidden || !stage.offsetParent) return;
      const turned = Math.abs(rotation.x - HOME.x) > 0.001 || Math.abs(rotation.y - HOME.y) > 0.001;
      if (!drag && turned && now - releasedAt > RESET_DELAY_MS) {
        if (Math.abs(rotation.y - HOME.y) > Math.PI) rotation.y -= Math.round((rotation.y - HOME.y) / (2 * Math.PI)) * 2 * Math.PI;
        const ease = 1 - Math.exp(-seconds / 0.18);
        rotation = {
          x: Math.abs(rotation.x - HOME.x) < 0.001 ? HOME.x : rotation.x + (HOME.x - rotation.x) * ease,
          y: Math.abs(rotation.y - HOME.y) < 0.001 ? HOME.y : rotation.y + (HOME.y - rotation.y) * ease,
        };
        dirty = true;
      }
      if (!dirty) return;
      dirty = false;
      pivot.rotation.set(rotation.x, rotation.y, 0);
      cssPivot.rotation.copy(pivot.rotation);
      cssPivot.updateMatrixWorld(true);
      // The eyes sit behind the front: hide them once the front turns away.
      normal.set(0, 0, 1).applyQuaternion(cssPivot.quaternion);
      eyePosition.set(0, 0, CENTER.y).applyQuaternion(cssPivot.quaternion);
      toCamera.copy(camera.position).sub(eyePosition).normalize();
      face.style.opacity = normal.dot(toCamera) > 0.12 ? '1' : '0';
      renderer.render(scene, camera);
      overlay.render(cssScene, camera);
    };
    requestAnimationFrame(frame);
    if (fixed) {
      // The logo: always awake, always focused (yellow eyes with the star iris), never reacting.
      face.dataset.eyePhase = 'attentive';
      face.dataset.active = 'on';
      return null;
    }
    return face;
  };
})();
