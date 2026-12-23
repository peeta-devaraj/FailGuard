import { useEffect, useRef } from 'react';

const width = 520;
const height = 320;
const scale = 435;
const center = [258, 164];
const cubeHalf = 0.02;
const sourceInk = '#fb9a83';
const targetInk = '#91e7c5';

const plan = ([x, y]) => [center[0] + x * scale, center[1] - y * scale];
const perspective = ([x, y, z]) => [300 + (x * 0.72 + y * 0.64) * 451, 211 + (x * 0.25 - y * 0.40 - z * 0.81) * 331];

function path(context, points, color, fill = null, lineWidth = 1) {
  context.beginPath();
  points.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
  if (fill) {
    context.closePath();
    context.fillStyle = fill;
    context.fill();
  }
  context.lineWidth = lineWidth;
  context.strokeStyle = color;
  context.stroke();
}

function dot(context, [x, y], radius, color) {
  context.beginPath();
  context.arc(x, y, radius, 0, 2 * Math.PI);
  context.fillStyle = color;
  context.fill();
}

function label(context, text, x, y, color = '#a5afbd') {
  context.font = '500 13px Geist, system-ui, sans-serif';
  context.fillStyle = color;
  context.fillText(text, x, y);
}

function drawPlan(context, setup, point, invalid) {
  for (let tick = -30; tick <= 30; tick += 5) {
    const offset = tick / 100;
    const color = tick === 0 ? '#435565' : '#26333d';
    path(context, [plan([offset, -.31]), plan([offset, .31])], color);
    path(context, [plan([-.47, offset]), plan([.47, offset])], color);
  }
  const [left, top] = plan([setup.bounds.x_cm[0] / 100, setup.bounds.y_cm[1] / 100]);
  const [right, bottom] = plan([setup.bounds.x_cm[1] / 100, setup.bounds.y_cm[0] / 100]);
  context.fillStyle = '#91e7c511';
  context.fillRect(left, top, right - left, bottom - top);
  context.setLineDash([5, 5]);
  context.strokeStyle = '#91e7c5';
  context.strokeRect(left, top, right - left, bottom - top);
  context.setLineDash([]);

  const initial = setup.initial_frame;
  path(context, [...initial.arm, initial.tcp].map(plan), '#667a89', null, 4);
  initial.fingers.forEach(finger => dot(context, plan(finger), 3, '#a5afbd'));
  [initial.target, point.map(value => value / 100)].forEach((cube, index) => {
    const [x, y] = plan(cube);
    const half = cubeHalf * scale;
    const color = index ? sourceInk : targetInk;
    context.strokeStyle = index && invalid ? '#ff594f' : color;
    context.lineWidth = index ? 3 : 2;
    context.fillStyle = color + '50';
    context.fillRect(x - half, y - half, half * 2, half * 2);
    context.strokeRect(x - half, y - half, half * 2, half * 2);
  });
  label(context, 'Target', ...plan([initial.target[0] + .036, initial.target[1] - .008]), targetInk);
  label(context, '+Y', center[0] + 8, 26);
  label(context, '+X', width - 42, center[1] - 8);
}

function drawCube(context, [x, y, z], color) {
  const h = cubeHalf;
  const top = [[x-h,y-h,z+h], [x+h,y-h,z+h], [x+h,y+h,z+h], [x-h,y+h,z+h]].map(perspective);
  const front = [[x+h,y-h,z-h], [x+h,y+h,z-h]].map(perspective);
  path(context, [top[1], front[0], front[1], top[2]], color, color + '69');
  path(context, top, color, color + 'ad');
}

function drawFrame(context, sample) {
  const plane = [[-.68,-.34,0], [.30,-.34,0], [.30,.36,0], [-.68,.36,0]];
  path(context, plane.map(perspective), '#435565', '#1b2730');
  for (let tick = -6; tick <= 2; tick++) {
    const x = tick / 10;
    path(context, [[x,-.34,0], [x,.36,0]].map(perspective), '#2c3d48');
  }
  for (let tick = -3; tick <= 3; tick++) {
    const y = tick / 10;
    path(context, [[-.68,y,0], [.30,y,0]].map(perspective), '#2c3d48');
  }
  for (const cube of [sample.target, sample.source]) {
    dot(context, perspective([cube[0], cube[1], 0]), 9, '#111821');
  }
  const arm = sample.arm.map(perspective);
  path(context, arm, '#11181e', null, 17);
  path(context, arm, '#a5bac9', null, 11);
  arm.forEach(point => {
    dot(context, point, 9, '#3e505f');
    dot(context, point, 4, '#ccd6de');
  });
  sample.fingers.forEach(finger => path(context, [arm.at(-1), perspective(finger)], '#d4e0e8', null, 5));
  drawCube(context, sample.target, targetInk);
  drawCube(context, sample.source, sourceInk);
}

export function CubeScene({ setup, point, invalid, sample, description, onPlace }) {
  const canvas = useRef(null);

  useEffect(() => {
    const context = canvas.current.getContext('2d');
    if (!context) return;
    context.fillStyle = '#10171e';
    context.fillRect(0, 0, width, height);
    context.lineCap = 'round';
    context.lineJoin = 'round';
    if (sample) drawFrame(context, sample);
    else drawPlan(context, setup, point, invalid);
  }, [setup, point, invalid, sample]);

  function place(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - box.left) * width / box.width;
    const y = (event.clientY - box.top) * height / box.height;
    const next = [(x - center[0]) / scale, (center[1] - y) / scale];
    const point = next.map((value, index) => {
      const [low, high] = index ? setup.bounds.y_cm : setup.bounds.x_cm;
      return Math.min(high, Math.max(low, Math.round(value * 200) / 2));
    });
    onPlace(point);
  }

  return <canvas ref={canvas} width={width} height={height} role="img" aria-label={description}
    className={onPlace ? 'cube-canvas cube-editor' : 'cube-canvas'}
    onPointerDown={onPlace ? event => {
      if (event.button !== 0) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      place(event);
    } : undefined}
    onPointerMove={onPlace ? event => {
      if (event.currentTarget.hasPointerCapture(event.pointerId)) place(event);
    } : undefined} />;
}
