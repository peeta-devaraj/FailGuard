import { useEffect, useRef, useState } from 'react';
import {
  BoxGeometry, Color, DirectionalLight, Euler, GridHelper, Group, HemisphereLight, LineLoop,
  LineBasicMaterial, BufferGeometry, Mesh, MeshStandardMaterial, PerspectiveCamera, Plane,
  PlaneGeometry, Raycaster, Scene, Sphere, Vector2, Vector3, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { CubeScene } from './cube-scene.jsx';

const api = `${import.meta.env.BASE_URL}api/cube-placement/`;
const tableUp = new Vector3(0, 0, 1);
const cameraTarget = [-0.20, 0.02, 0.27];
const cameraPosition = [0.87, 0.98, 0.80];

function applyPose(node, position, rotation) {
  const [w, x, y, z] = rotation;
  node.position.set(...position);
  node.quaternion.set(x, y, z, w).normalize();
}

function disposeScene(scene) {
  const resources = new Set();
  scene.traverse(node => {
    if (node.geometry) resources.add(node.geometry);
    if (!node.material) return;
    for (const material of [node.material].flat()) {
      resources.add(material);
      Object.values(material).filter(value => value?.isTexture).forEach(texture => resources.add(texture));
    }
  });
  resources.forEach(resource => resource.dispose());
}

function makeScene(canvas, setup, current, updateStatus) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio ?? 1, 1.5));
  const scene = new Scene();
  scene.background = new Color('#18232c');
  const camera = new PerspectiveCamera(35, 1, 0.02, 15);
  camera.up.copy(tableUp);
  const orbit = new OrbitControls(camera, canvas);
  orbit.minDistance = 0.6;
  orbit.maxDistance = 3;
  orbit.maxPolarAngle = Math.PI / 2 - 0.05;
  orbit.enablePan = false;

  function render() { renderer.render(scene, camera); }
  function home() {
    camera.position.set(...cameraPosition);
    orbit.target.set(...cameraTarget);
    orbit.update();
    render();
  }
  orbit.addEventListener('change', render);
  scene.add(new HemisphereLight(0xeaf4ff, 0x575d66, 2.4));
  const key = new DirectionalLight(0xffebd2, 3.2);
  key.position.set(1.1, -.7, 2.8);
  scene.add(key);
  const floor = new Mesh(new PlaneGeometry(22, 22), new MeshStandardMaterial({ color: '#33434d', roughness: 1 }));
  floor.position.z = setup.panda_rig.table.position[2] - 0.01;
  const grid = new GridHelper(22, 70, '#566571', '#465762');
  grid.rotation.x = Math.PI / 2;
  grid.position.z = floor.position.z + 0.003;
  scene.add(floor, grid);

  const rig = setup.panda_rig;
  const arm = rig.arm.map(() => new Group());
  const fingers = rig.fingers.map(() => new Group());
  const table = new Group();
  table.position.set(...rig.table.position);
  table.rotation.z = rig.table.yaw;
  table.scale.setScalar(rig.table.scale);
  const cubeGeometry = new BoxGeometry(0.04, 0.04, 0.04);
  const sourceMaterial = new MeshStandardMaterial({ color: '#ec4837', roughness: 0.56 });
  const source = new Mesh(cubeGeometry, sourceMaterial);
  const target = new Mesh(cubeGeometry, new MeshStandardMaterial({ color: '#42d398', roughness: 0.56 }));
  const [x1, x2] = setup.bounds.x_cm.map(x => x / 100);
  const [y1, y2] = setup.bounds.y_cm.map(y => y / 100);
  const zone = new LineLoop(new BufferGeometry().setFromPoints([
    new Vector3(x1, y1, 0.002), new Vector3(x2, y1, 0.002),
    new Vector3(x2, y2, 0.002), new Vector3(x1, y2, 0.002),
  ]), new LineBasicMaterial({ color: '#91e7c5', depthTest: false, transparent: true, opacity: .95 }));
  zone.renderOrder = 4;
  scene.add(...arm, ...fingers, table, source, target, zone);

  function show() {
    const { sample, point, invalid, editable, replaying } = current.current;
    const pose = sample ?? setup.initial_frame;
    const rotations = pose.orientation_wxyz;
    arm.forEach((node, index) => applyPose(node, pose.arm[index], rotations.arm[index]));
    fingers.forEach((node, index) => applyPose(node, pose.fingers[index], rotations.fingers[index]));
    applyPose(target, pose.target, rotations.target);
    applyPose(source, sample ? pose.source : [point[0] / 100, point[1] / 100, pose.source[2]], rotations.source);
    sourceMaterial.color.set(invalid && !sample ? '#fb685d' : '#ec4837');
    sourceMaterial.emissive.set(invalid && !sample ? '#55130d' : '#000000');
    zone.visible = !replaying;
    if (!editable) canvas.style.cursor = 'grab';
    render();
  }

  const ray = new Raycaster();
  const pointer = new Vector2();
  const hit = new Vector3();
  const offset = new Vector3();
  const dragPlane = new Plane(tableUp, -0.02);
  const sourceHit = new Sphere(source.position, 0.035);
  let dragging = null;

  function updateRay(event) {
    const rect = canvas.getBoundingClientRect();
    pointer.set((event.clientX - rect.left) / rect.width * 2 - 1,
      1 - (event.clientY - rect.top) / rect.height * 2);
    ray.setFromCamera(pointer, camera);
  }

  function start(event) {
    if (!current.current.editable || event.button !== 0 || dragging !== null) return;
    updateRay(event);
    if (!ray.ray.intersectsSphere(sourceHit) || !ray.ray.intersectPlane(dragPlane, hit)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    offset.subVectors(source.position, hit);
    dragging = event.pointerId;
    canvas.setPointerCapture(event.pointerId);
    canvas.style.cursor = 'grabbing';
  }

  function move(event) {
    if (!current.current.editable) return;
    updateRay(event);
    if (dragging === null) {
      canvas.style.cursor = ray.ray.intersectsSphere(sourceHit) ? 'move' : 'grab';
      return;
    }
    if (dragging !== event.pointerId) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!ray.ray.intersectPlane(dragPlane, hit)) return;
    hit.add(offset);
    current.current.onPlace([Math.min(x2, Math.max(x1, hit.x)) * 100,
      Math.min(y2, Math.max(y1, hit.y)) * 100].map(value => Number(value.toFixed(3))));
  }

  function stop(event) {
    if (dragging !== event.pointerId) return;
    event.stopImmediatePropagation();
    dragging = null;
    canvas.style.cursor = 'move';
  }

  function lost(event) {
    event.preventDefault();
    updateStatus('fallback');
  }

  const events = { pointerdown: start, pointermove: move, pointerup: stop,
    pointercancel: stop, lostpointercapture: stop, webglcontextlost: lost };
  Object.entries(events).forEach(([name, listener]) => canvas.addEventListener(name, listener, true));
  const size = new ResizeObserver(() => {
    const { width, height } = canvas.getBoundingClientRect();
    if (!height || !width) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    render();
  });
  size.observe(canvas);
  home();
  show();

  let disposed = false;
  const loader = new GLTFLoader();
  const models = new Map();
  function load(asset) {
    if (!models.has(asset)) models.set(asset, loader.loadAsync(api + asset).then(({ scene: model }) => {
      if (disposed) disposeScene(model);
      return model;
    }));
    return models.get(asset);
  }

  async function attach(node, { asset, xyz, rpy, scale }) {
    const model = await load(asset);
    if (disposed) return;
    const mesh = model.clone(true);
    mesh.position.set(...xyz);
    mesh.rotation.set(...rpy, 'ZYX');
    mesh.scale.set(...scale);
    node.add(mesh);
  }

  Promise.all([
    ...arm.flatMap((node, index) => rig.arm[index].map(visual => attach(node, visual))),
    ...fingers.flatMap((node, index) => rig.fingers[index].map(visual => attach(node, visual))),
    load(rig.table.asset).then(model => { if (!disposed) table.add(model); }),
  ]).then(() => {
    if (disposed) return;
    render();
    updateStatus('ready');
  }).catch(() => { if (!disposed) updateStatus('fallback'); });

  return { show, home, dispose() {
    disposed = true;
    size.disconnect();
    Object.entries(events).forEach(([name, listener]) => canvas.removeEventListener(name, listener, true));
    orbit.dispose();
    disposeScene(scene);
    renderer.dispose();
  } };
}

export default function PandaScene({ setup, point, invalid, onPlace, sample, replaying, runStatus }) {
  const canvas = useRef(null);
  const player = useRef(null);
  const current = useRef(null);
  const [status, setStatus] = useState('loading');

  useEffect(() => {
    current.current = { point, invalid, sample, replaying, onPlace, editable: Boolean(onPlace) };
    player.current?.show();
  }, [point, invalid, sample, replaying, onPlace]);

  useEffect(() => {
    if (status === 'fallback') return;
    if (!setup.panda_rig || !setup.initial_frame.orientation_wxyz) {
      setStatus('fallback');
      return;
    }
    try {
      player.current = makeScene(canvas.current, setup, current, setStatus);
    } catch {
      setStatus('fallback');
    }
    return () => {
      player.current?.dispose();
      player.current = null;
    };
  }, [setup, status === 'fallback']);

  if (status === 'fallback') return <div className="panda-stage" data-scene-state="fallback">
    <CubeScene setup={setup} point={point} invalid={invalid} sample={sample} onPlace={onPlace}
      description="Tabletop and robot schematic" />
    <p className="panda-stage-message" role="status">3D view unavailable. The schematic and simulation controls are available.</p>
    {runStatus && <p className="panda-run-status" data-kind={runStatus.kind} role="status">{runStatus.label}</p>}
  </div>;

  return <div className="panda-stage" data-scene-state={status}>
    <canvas className="panda-canvas" ref={canvas} role="img"
      aria-label={replaying ? '3D Panda simulation' : '3D Panda tabletop. Drag the red cube or use the X and Y controls.'} />
    {status === 'loading' ? <p className="panda-stage-message" role="status">Loading the Panda scene…</p> :
      <button type="button" className="btn panda-home" onClick={() => player.current?.home()}>Reset camera</button>}
    {status === 'ready' && runStatus && <p className="panda-run-status" data-kind={runStatus.kind} role="status">{runStatus.label}</p>}
  </div>;
}
