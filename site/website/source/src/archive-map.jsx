import { useRef } from 'react';
import { labBounds, number, place } from './archive-index.mjs';
import { planning } from './experiment-geometry.mjs';

// 11 units = 1 cm. X runs from -20 to 20 cm, Y from 30 down to -25 cm.
const zoom = 11;
const view = { x_cm: [-20, 20], y_cm: [-25, 30] };
const x = value => (value - view.x_cm[0]) * zoom;
const y = value => (view.y_cm[1] - value) * zoom;
const box = ({ x_cm, y_cm }) => ({ x: x(x_cm[0]), y: y(y_cm[1]), width: (x_cm[1] - x_cm[0]) * zoom, height: (y_cm[1] - y_cm[0]) * zoom });
const clamp = (value, [low, high]) => Math.min(high, Math.max(low, value));
const inView = point => point[0] >= view.x_cm[0] && point[0] <= view.x_cm[1] && point[1] >= view.y_cm[0] && point[1] <= view.y_cm[1];

export default function ArchiveMap({ setup, places, selected, draft, edited, learned, showPlanning, onPlace, onPick }) {
  const press = useRef(null);
  const target = setup.target_cm;
  const shown = edited && inView(draft);
  // The label sits on the side away from the map edge and the selected ring.
  const labelLeft = draft[0] > 13 || selected.sources.some(([sx, sy]) => sx > draft[0] && sx - draft[0] < 8 && Math.abs(sy - draft[1]) < 3);

  function put(event) {
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(event.currentTarget.getScreenCTM().inverse());
    onPlace([clamp(point.x / zoom + view.x_cm[0], view.x_cm), clamp(view.y_cm[1] - point.y / zoom, view.y_cm)]
      .map(value => String(Number(value.toFixed(3)))));
  }

  // A mouse drags the draft. A finger scrolls the page, taps to place, or drags the draft ring.
  function down(event) {
    if (event.button !== 0 || press.current) return;
    const pin = event.target.closest('[data-pin]')?.dataset.pin;
    const drag = !pin && (event.pointerType === 'mouse' || Boolean(event.target.closest('.pin-draft')));
    press.current = { id: event.pointerId, pin, drag, x: event.clientX, y: event.clientY };
    if (!drag) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    put(event);
  }
  function up(event) {
    const start = press.current;
    if (start?.id !== event.pointerId) return;
    press.current = null;
    const still = Math.hypot(event.clientX - start.x, event.clientY - start.y) < 7;
    if (start.pin && still) onPick(start.pin);
    else if (start.drag || still) put(event);
  }

  return <svg className="archive-map" viewBox="0 0 440 605" role="img"
    aria-label={`Map of ${places.length} starting positions. Selected ${selected.id} at ${selected.sources.map(place).join(' and ')} cm.`
      + (edited ? ` Draft at ${place(draft)} cm.` : '') + ' Use the table and the X and Y fields for keyboard control.'}
    onPointerDown={down} onPointerUp={up} onPointerCancel={() => { press.current = null; }}
    onPointerMove={event => { if (press.current?.drag && press.current.id === event.pointerId) put(event); }}>
    <defs>
      <clipPath id="planning-bounds"><rect {...box({ x_cm: [-planning.halfExtent, planning.halfExtent], y_cm: [-planning.halfExtent, planning.halfExtent] })} /></clipPath>
      <clipPath id="historical-bounds"><rect {...box(setup.bounds)} /></clipPath>
      <mask id="planning-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="440" height="605">
        <rect width="440" height="605" fill="white" />
        <circle cx={x(planning.baseX)} cy={y(0)} r={planning.minimumRadius * zoom} fill="black" />
        <circle cx={x(target[0])} cy={y(target[1])} r={planning.targetClearance * zoom} fill="black" />
      </mask>
    </defs>
    {learned && showPlanning && <g className="map-planning" clipPath="url(#planning-bounds)" mask="url(#planning-mask)">
      <circle cx={x(planning.baseX)} cy={y(0)} r={planning.maximumRadius * zoom} />
    </g>}
    <path className="map-axes" d={`M${x(0)} 0V605M0 ${y(0)}H440`} />
    <text x={x(0) + 6} y="598">Y</text><text x="428" y={y(0) - 6}>X</text>
    <rect className="map-range" {...box(labBounds)} />
    <text x={x(-16) + 5} y={y(23) - 17}>Lab ±16 × ±23 cm</text>
    {learned && <>
      <rect className="map-range map-historical" {...box(setup.bounds)} />
      <circle className="map-clearance" clipPath="url(#historical-bounds)" cx={x(target[0])} cy={y(target[1])} r={setup.clearance_cm * zoom} />
      <text x={x(-12) + 7} y={y(20) + 36}>Historical ±12 × ±20 cm</text>
    </>}
    <rect className="map-target" x={x(target[0]) - 7} y={y(target[1]) - 7} width="14" height="14" />
    <text x={x(target[0]) + 13} y={y(target[1]) + 4}>target</text>
    {places.map(({ key, point, rows, visible }) => {
      const historical = rows.some(row => row.group === 'demonstration');
      const comparison = rows.some(row => row.group === 'comparison');
      const [px, py] = [x(point[0]), y(point[1])];
      const active = selected.sources.some(source => source.join() === point.join());
      return <g key={key} data-pin={visible.length ? key : undefined} className={visible.length ? 'pin' : 'pin pin-off'}>
        <title>{`${rows.length} recording${rows.length > 1 ? 's' : ''} at ${place(point)} cm`}</title>
        <circle cx={px} cy={py} r="14" className="pin-hit" />
        {historical && <rect x={px + (comparison ? 6 : -5)} y={py + (comparison ? 2 : -5)} width="10" height="10" className="pin-historical" />}
        {comparison && <circle cx={px} cy={py} r="6" className="pin-comparison" />}
        {rows.length > 1 && <text x={px + (active ? 17 : 10)} y={py - (active ? 13 : 9)}>{rows.length}</text>}
      </g>;
    })}
    {selected.sources.map((point, lane) => <g key={point.join()} className="pin-mark">
      <circle cx={x(point[0])} cy={y(point[1])} r="13" className="pin-selected" />
      {selected.sources.length > 1 && <text x={x(point[0])} y={y(point[1]) + 28} textAnchor="middle">{'AB'[lane]}</text>}
    </g>)}
    {shown && <g className="pin-draft">
      <circle cx={x(draft[0])} cy={y(draft[1])} r="22" className="pin-hit" />
      <circle cx={x(draft[0])} cy={y(draft[1])} r="13" className="pin-ring" />
      <text x={x(draft[0]) + (labelLeft ? -17 : 17)} y={y(draft[1]) + 18} textAnchor={labelLeft ? 'end' : 'start'}>draft</text>
    </g>}
  </svg>;
}

export const offMap = point => !inView(point);
export const viewText = `X ${view.x_cm.map(number).join(' to ')} cm, Y ${view.y_cm.map(number).join(' to ')} cm`;
